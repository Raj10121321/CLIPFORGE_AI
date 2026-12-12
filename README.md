# ClipForge AI

ClipForge AI turns authorized videos into short-form clips using a JavaScript Next.js frontend, FastAPI, Celery/Redis, Faster-Whisper, a configurable OpenAI-compatible GPT-OSS endpoint, and FFmpeg.

## Project status

- [x] Phase 1: repository baseline and architecture plan
- [~] Phase 2: Docker foundation and backend infrastructure (implementation present; runtime verification blocked)
- [~] Phase 3: video ingestion and audio extraction
- [~] Phase 4: multilingual transcription
- [~] Phase 5: GPT-OSS integration and clip selection
- [~] Phase 6: clip rendering and subtitles
- [~] Phase 7: frontend and live job updates
- [ ] Phase 8: security, tests, and production hardening
- [ ] Phase 9: image builds and integration verification

The initial vertical slice is implemented, but has not yet been runtime-verified. It supports URL/upload job submission, worker processing, transcript persistence, validated LLM candidate selection, FFmpeg rendering, captions, progress events, clip downloads, and ZIP export. See [the architecture and implementation plan](docs/architecture-and-plan.md) for the detailed roadmap and current limitations.

## Run locally with Docker

1. Copy `.env.example` to `.env` and configure the GPU-hosted LLM endpoint and processing settings.
2. Start Docker Desktop / the Docker daemon.
3. Run `docker compose up --build` from the repository root.
4. Open `http://localhost:3000`; API health is at `http://localhost:8000/api/v1/health`.

The first Whisper run downloads the configured model into the worker runtime cache. Use content you own or are authorized to process. URL ingestion is limited to supported public YouTube URLs and does not bypass access controls.

## Important deployment limitation

The API currently uses a fixed local owner and has no authentication. Do not expose this deployment publicly or use it for multiple users until Phase 8 is complete. The implementation and test suite also need runtime verification before production use.
