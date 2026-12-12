import asyncio
import json
import logging
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import get_db
from app.models import Clip, Export, JobStatus, ProcessingJob, TranscriptSegment, Video
from app.schemas import ClipUpdate, RenderRequest, VideoCreate
from app.services.media import media_dir, validate_public_url
from app.workers.tasks import export_clips_task, process_video, rerender_clip_task

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("clipforge")
settings = get_settings()
app = FastAPI(title="ClipForge AI API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.allowed_origins.split(",")], allow_credentials=True, allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])


def serialize_job(job: ProcessingJob):
    return {"id": job.id, "video_id": job.video_id, "status": job.status.value, "progress": job.progress, "stage": job.stage, "error": job.error, "created_at": job.created_at.isoformat(), "updated_at": job.updated_at.isoformat()}


@app.get("/api/v1/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(__import__("sqlalchemy").text("SELECT 1"))
        return {"status": "ok", "database": "ok"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail={"code": "database_unavailable", "message": str(exc)}) from exc


def create_job(db: Session, video: Video, options: dict):
    job = ProcessingJob(video_id=video.id)
    db.add(job); db.commit(); db.refresh(job)
    process_video.delay(video.id, job.id, options["clip_count"], options["min_duration"], options["max_duration"], options["aspect_ratio"], options.get("language"))
    return job


@app.post("/api/v1/videos", status_code=202)
def submit_video(body: VideoCreate, db: Session = Depends(get_db)):
    if body.min_duration > body.max_duration:
        raise HTTPException(422, detail={"code": "invalid_duration", "message": "min_duration must not exceed max_duration"})
    try:
        validate_public_url(str(body.url))
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "unsupported_source", "message": str(exc)}) from exc
    video = Video(source_url=str(body.url), filename="", owner_id="local-user")
    db.add(video); db.commit(); db.refresh(video)
    job = create_job(db, video, body.model_dump())
    return {"video": {"id": video.id, "filename": video.filename, "source_url": video.source_url}, "job": serialize_job(job)}


@app.post("/api/v1/videos/upload", status_code=202)
async def upload_video(file: UploadFile = File(...), clip_count: int = 5, min_duration: int = 15, max_duration: int = 60, aspect_ratio: str = "9:16", language: str | None = None, db: Session = Depends(get_db)):
    if clip_count < 1 or clip_count > 20 or min_duration < 5 or min_duration > max_duration or aspect_ratio not in {"9:16", "16:9", "1:1"}:
        raise HTTPException(422, detail={"code": "invalid_options", "message": "Invalid clip options"})
    suffix = Path(file.filename or "video.mp4").suffix.lower()
    if suffix not in {".mp4", ".mov", ".mkv", ".webm"}:
        raise HTTPException(415, detail={"code": "unsupported_media", "message": "Upload MP4, MOV, MKV, or WebM video"})
    video = Video(filename="", owner_id="local-user")
    db.add(video); db.commit(); db.refresh(video)
    target = media_dir(video.id) / f"upload{suffix}"
    size = 0
    try:
        with target.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise HTTPException(413, detail={"code": "upload_too_large", "message": "Upload exceeds configured limit"})
                output.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        db.delete(video); db.commit()
        raise
    video.filename = str(target); db.commit()
    options = {"clip_count": clip_count, "min_duration": min_duration, "max_duration": max_duration, "aspect_ratio": aspect_ratio, "language": language or None}
    job = create_job(db, video, options)
    return {"video": {"id": video.id, "filename": file.filename}, "job": serialize_job(job)}


@app.get("/api/v1/videos/{video_id}")
def get_video(video_id: str, db: Session = Depends(get_db)):
    video = db.get(Video, video_id)
    if not video: raise HTTPException(404, detail={"code": "not_found", "message": "Video not found"})
    return {"id": video.id, "filename": Path(video.filename).name if video.filename else "Pending download", "duration": video.duration, "created_at": video.created_at.isoformat()}


@app.get("/api/v1/videos/{video_id}/transcript")
def transcript(video_id: str, db: Session = Depends(get_db)):
    if not db.get(Video, video_id): raise HTTPException(404, detail="Video not found")
    return {"segments": [{"start": s.start, "end": s.end, "text": s.text, "language": s.language} for s in db.query(TranscriptSegment).filter_by(video_id=video_id).order_by(TranscriptSegment.start).all()]}


@app.get("/api/v1/videos/{video_id}/clips")
def clips(video_id: str, db: Session = Depends(get_db)):
    if not db.get(Video, video_id): raise HTTPException(404, detail="Video not found")
    return [{"id": c.id, "start_time": c.start_time, "end_time": c.end_time, "title": c.title, "hook": c.hook, "reason": c.reason, "category": c.category, "viral_potential": c.viral_potential, "context_score": c.context_score, "transcript": c.transcript, "speech_language": c.speech_language, "caption_enabled": c.caption_enabled, "download_url": f"/api/v1/clips/{c.id}/download" if c.file_path else None} for c in db.query(Clip).filter_by(video_id=video_id).all()]


@app.get("/api/v1/jobs/{job_id}")
def get_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if not job: raise HTTPException(404, detail={"code": "not_found", "message": "Job not found"})
    return serialize_job(job)


@app.get("/api/v1/jobs/{job_id}/events")
async def job_events(job_id: str, db: Session = Depends(get_db)):
    if not db.get(ProcessingJob, job_id): raise HTTPException(404, detail="Job not found")
    async def stream():
        last = None
        while True:
            with next(get_db()) as session:
                job = session.get(ProcessingJob, job_id)
                state = serialize_job(job)
            if state != last:
                yield f"data: {json.dumps(state)}\n\n"; last = state
            if state["status"] in {"completed", "failed", "cancelled"}: break
            await asyncio.sleep(1)
    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/v1/jobs/{job_id}/cancel")
def cancel_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if not job: raise HTTPException(404, detail="Job not found")
    if job.status in {JobStatus.completed, JobStatus.failed}: raise HTTPException(409, detail="Job is already finished")
    job.status = JobStatus.cancelled; job.stage = "cancelled"; db.commit()
    return serialize_job(job)


@app.get("/api/v1/clips/{clip_id}/download")
def download_clip(clip_id: str, db: Session = Depends(get_db)):
    clip = db.get(Clip, clip_id)
    if not clip or not clip.file_path or not Path(clip.file_path).is_file(): raise HTTPException(404, detail="Clip not ready")
    return FileResponse(clip.file_path, media_type="video/mp4", filename=f"{clip.title[:80]}.mp4")


@app.patch("/api/v1/clips/{clip_id}")
def update_clip(clip_id: str, body: ClipUpdate, db: Session = Depends(get_db)):
    clip = db.get(Clip, clip_id)
    if not clip: raise HTTPException(404, detail="Clip not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(clip, field, value)
    db.commit()
    return {"id": clip.id, "title": clip.title, "hook": clip.hook, "caption_enabled": clip.caption_enabled}


@app.post("/api/v1/clips/{clip_id}/render", status_code=202)
def rerender_clip(clip_id: str, body: RenderRequest, db: Session = Depends(get_db)):
    clip = db.get(Clip, clip_id)
    if not clip: raise HTTPException(404, detail="Clip not found")
    video = db.get(Video, clip.video_id)
    job = ProcessingJob(video_id=video.id, status=JobStatus.queued, stage="queued")
    db.add(job); db.commit(); db.refresh(job)
    rerender_clip_task.delay(clip.id, job.id, body.aspect_ratio, body.captions)
    return serialize_job(job)


@app.post("/api/v1/videos/{video_id}/export", status_code=202)
def export_video(video_id: str, db: Session = Depends(get_db)):
    video = db.get(Video, video_id)
    if not video: raise HTTPException(404, detail="Video not found")
    if not db.query(Clip).filter(Clip.video_id == video_id, Clip.file_path.is_not(None)).count():
        raise HTTPException(409, detail={"code": "clips_not_ready", "message": "There are no rendered clips to export"})
    export = Export(video_id=video_id)
    db.add(export); db.commit(); db.refresh(export)
    export_clips_task.delay(export.id)
    return {"id": export.id, "status": export.status, "status_url": f"/api/v1/exports/{export.id}"}


@app.get("/api/v1/exports/{export_id}")
def get_export(export_id: str, db: Session = Depends(get_db)):
    export = db.get(Export, export_id)
    if not export: raise HTTPException(404, detail="Export not found")
    return {"id": export.id, "status": export.status, "download_url": f"/api/v1/exports/{export.id}/download" if export.archive_path else None}


@app.get("/api/v1/exports/{export_id}/download")
def download_export(export_id: str, db: Session = Depends(get_db)):
    export = db.get(Export, export_id)
    if not export or not export.archive_path or not Path(export.archive_path).is_file():
        raise HTTPException(404, detail="Export is not ready")
    return FileResponse(export.archive_path, media_type="application/zip", filename="clipforge-export.zip")
