import asyncio
import zipfile
from pathlib import Path

from app.db import SessionLocal
from app.core.config import get_settings
from app.models import Clip, Export, JobStatus, ProcessingJob, TranscriptSegment, Video
from app.services.llm import select_clips
from app.services.media import download_youtube, extract_audio, media_dir, probe_duration, render_clip, run_process, write_srt
from app.workers.celery_app import celery


def update_job(job_id: str, status: JobStatus, progress: int, stage: str, error: str | None = None):
    with SessionLocal() as db:
        job = db.get(ProcessingJob, job_id)
        if job:
            job.status, job.progress, job.stage, job.error = status, progress, stage, error
            db.commit()


@celery.task(bind=True, max_retries=2)
def process_video(self, video_id: str, job_id: str, count: int, min_duration: int, max_duration: int, aspect: str, language: str | None = None):
    try:
        asyncio.run(_process(video_id, job_id, count, min_duration, max_duration, aspect, language))
    except Exception as exc:
        raise self.retry(exc=exc, countdown=5 * (self.request.retries + 1))


async def _process(video_id: str, job_id: str, count: int, min_duration: int, max_duration: int, aspect: str, language: str | None = None):
    with SessionLocal() as db:
        video = db.get(Video, video_id)
        if not video:
            update_job(job_id, JobStatus.failed, 0, "failed", "Video record not found")
            return
        source_url = video.source_url
        filename = video.filename
    try:
        if is_cancelled(job_id):
            return
        update_job(job_id, JobStatus.processing, 5, "ingesting")
        source = await download_youtube(source_url, video_id) if source_url else Path(filename)
        duration = await probe_duration(source)
        if duration <= 0 or duration > get_settings().max_video_seconds:
            raise RuntimeError("Video duration is outside the configured limit")
        with SessionLocal() as db:
            video = db.get(Video, video_id); video.duration = duration; video.filename = str(source); db.commit()
        audio = media_dir(video_id) / "audio.wav"
        await extract_audio(source, audio)
        update_job(job_id, JobStatus.transcribing, 20, "transcribing")
        if is_cancelled(job_id):
            return
        from faster_whisper import WhisperModel
        config = get_settings()
        model = WhisperModel(config.whisper_model, device=config.whisper_device, compute_type=config.whisper_compute_type)
        segments_iter, info = model.transcribe(str(audio), beam_size=5, vad_filter=True, language=language)
        segments = [{"start": float(x.start), "end": float(x.end), "text": x.text.strip()} for x in segments_iter]
        with SessionLocal() as db:
            db.query(TranscriptSegment).filter_by(video_id=video_id).delete()
            db.add_all([TranscriptSegment(video_id=video_id, **s, language=info.language) for s in segments]); db.commit()
        update_job(job_id, JobStatus.analyzing, 55, "analyzing")
        if is_cancelled(job_id):
            return
        # Analyze bounded transcript windows with timestamp overlap; absolute times stay intact.
        windows = [segments[i:i + 100] for i in range(0, len(segments), 90)]
        candidates = []
        for window in windows:
            transcript = "\n".join(f"[{s['start']:.2f}-{s['end']:.2f}] {s['text']}" for s in window)
            result = await select_clips(transcript, duration, count, min_duration, max_duration)
            candidates.extend(result.clips)
        valid = []
        for clip in sorted(candidates, key=lambda c: c.viral_potential * 0.6 + c.context_score * 0.4, reverse=True):
            if clip.start_time >= clip.end_time or clip.end_time > duration or not min_duration <= clip.end_time - clip.start_time <= max_duration:
                continue
            if any((min(clip.end_time, prior.end_time) - max(clip.start_time, prior.start_time)) / min(clip.end_time - clip.start_time, prior.end_time - prior.start_time) > 0.7 for prior in valid):
                continue
            clip.transcript = " ".join(s["text"] for s in segments if s["end"] > clip.start_time and s["start"] < clip.end_time)
            clip.speech_language = info.language or clip.speech_language
            valid.append(clip)
            if len(valid) == count:
                break
        if not valid:
            raise RuntimeError("LLM produced no valid clip candidates")
        with SessionLocal() as db:
            db.query(Clip).filter_by(video_id=video_id).delete()
            clips = [Clip(video_id=video_id, **c.model_dump()) for c in valid]
            db.add_all(clips); db.commit()
            clip_ids = [c.id for c in clips]
        update_job(job_id, JobStatus.rendering, 70, "rendering")
        render_video.delay(video_id, job_id, clip_ids, aspect)
    except Exception as exc:
        if not is_cancelled(job_id):
            update_job(job_id, JobStatus.failed, 0, "failed", str(exc)[:2000])
        raise


def is_cancelled(job_id: str) -> bool:
    with SessionLocal() as db:
        job = db.get(ProcessingJob, job_id)
        return not job or job.status == JobStatus.cancelled


@celery.task(bind=True, max_retries=2)
def render_video(self, video_id: str, job_id: str, clip_ids: list[str], aspect: str):
    try:
        with SessionLocal() as db:
            video = db.get(Video, video_id)
            source = Path(video.filename)
            clips = db.query(Clip).filter(Clip.id.in_(clip_ids)).all()
            segments = [{"start": s.start, "end": s.end, "text": s.text} for s in db.query(TranscriptSegment).filter_by(video_id=video_id).all()]
        for index, clip in enumerate(clips, 1):
            if is_cancelled(job_id):
                return
            target = media_dir(video_id) / f"clip-{clip.id}.mp4"
            caption = None
            if clip.caption_enabled:
                caption = media_dir(video_id) / f"clip-{clip.id}.srt"
                write_srt(segments, clip.start_time, clip.end_time, caption)
            asyncio.run(render_clip(source, target, clip.start_time, clip.end_time, aspect, caption))
            with SessionLocal() as db:
                stored_clip = db.get(Clip, clip.id); stored_clip.file_path = str(target); db.commit()
            update_job(job_id, JobStatus.rendering, 70 + int(index / len(clips) * 29), f"rendered {index}/{len(clips)}")
        update_job(job_id, JobStatus.completed, 100, "completed")
    except Exception as exc:
        if not is_cancelled(job_id):
            update_job(job_id, JobStatus.failed, 0, "failed", str(exc)[:2000])
        raise self.retry(exc=exc, countdown=5 * (self.request.retries + 1))


@celery.task(bind=True, max_retries=2)
def rerender_clip_task(self, clip_id: str, job_id: str, aspect: str, captions: bool):
    try:
        with SessionLocal() as db:
            clip = db.get(Clip, clip_id)
            if not clip:
                raise RuntimeError("Clip no longer exists")
            source = Path(db.get(Video, clip.video_id).filename)
            segments = [{"start": x.start, "end": x.end, "text": x.text} for x in db.query(TranscriptSegment).filter_by(video_id=clip.video_id).all()]
            video_id, start, end = clip.video_id, clip.start_time, clip.end_time
            captions = captions and clip.caption_enabled
            target = media_dir(video_id) / f"clip-{clip.id}.mp4"
        update_job(job_id, JobStatus.rendering, 30, "rendering")
        subtitle = None
        if captions:
            subtitle = media_dir(video_id) / f"clip-{clip_id}.srt"
            write_srt(segments, start, end, subtitle)
        asyncio.run(render_clip(source, target, start, end, aspect, subtitle))
        with SessionLocal() as db:
            clip = db.get(Clip, clip_id); clip.file_path = str(target); db.commit()
        update_job(job_id, JobStatus.completed, 100, "completed")
    except Exception as exc:
        update_job(job_id, JobStatus.failed, 0, "failed", str(exc)[:2000])
        raise self.retry(exc=exc, countdown=5 * (self.request.retries + 1))


@celery.task(bind=True, max_retries=2)
def export_clips_task(self, export_id: str):
    with SessionLocal() as db:
        export = db.get(Export, export_id)
        if not export:
            return
        video_id = export.video_id
        clips = db.query(Clip).filter(Clip.video_id == video_id, Clip.file_path.is_not(None)).all()
        paths = [(clip.title, clip.file_path) for clip in clips]
        export.status = "processing"; db.commit()
    try:
        archive = media_dir(video_id) / f"export-{export_id}.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for title, raw_path in paths:
                path = Path(raw_path)
                if path.is_file():
                    bundle.write(path, arcname=f"{Path(title).name[:80]}.mp4")
        with SessionLocal() as db:
            export = db.get(Export, export_id); export.archive_path = str(archive); export.status = "completed"; db.commit()
    except Exception as exc:
        with SessionLocal() as db:
            export = db.get(Export, export_id)
            if export: export.status = "failed"; db.commit()
        raise self.retry(exc=exc, countdown=5 * (self.request.retries + 1))
