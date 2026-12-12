import json
import asyncio

import httpx

from app.core.config import get_settings
from app.schemas import ClipCandidateResponse


async def select_clips(transcript: str, duration: float, count: int, min_duration: int, max_duration: int) -> ClipCandidateResponse:
    settings = get_settings()
    if not settings.llm_base_url:
        raise RuntimeError("LLM_BASE_URL is not configured")
    prompt = f"""Analyze this timestamped transcript and select up to {count} compelling, self-contained short clips. Return ONLY JSON with a clips array. Each item fields: start_time, end_time, title, hook, reason, category, viral_potential (0..1), context_score (0..1), transcript, speech_language, caption_enabled. Times are seconds from original video, within 0..{duration}; duration should be {min_duration}..{max_duration} seconds when possible. Do not invent transcript text. Preserve the transcript's language and script. If quality is insufficient return fewer clips.\nTRANSCRIPT:\n{transcript[:50000]}"""
    headers = {"Authorization": f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
    last_error = None
    for attempt in range(3):
        try:
            async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
                response = await client.post(f"{settings.llm_base_url.rstrip('/')}/chat/completions", headers=headers, json={
                    "model": settings.llm_model, "temperature": 0.2,
                    "response_format": {"type": "json_object"},
                    "messages": [{"role": "system", "content": "You select video moments. Follow the requested JSON schema."}, {"role": "user", "content": prompt}],
                })
                response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            return ClipCandidateResponse.model_validate(json.loads(content))
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
            last_error = exc
            if attempt < 2:
                await asyncio.sleep(2 ** attempt)
    raise RuntimeError("LLM request failed after three attempts or returned invalid JSON/schema") from last_error
