# ClipForge AI: repository assessment and implementation plan

## 1. Existing repository analysis

### Baseline

At the start of Phase 1, the repository root contained no files or subdirectories. In particular, it had no frontend, backend, dependency manifests, Docker configuration, database migrations, tests, or existing documentation. No existing behavior or compatibility constraints could be verified.

### Consequences

- The application must be established from a clean baseline; there is no existing code to preserve or integrate.
- There are no automated checks to run in this phase.
- Runtime versions, package choices, and deployment assumptions need explicit configuration in Phase 2.
- A production-ready end-to-end claim is premature until the later phases are implemented and verified.

## 2. Proposed architecture

Use a modular Python/FastAPI application with separate worker processes and a JavaScript-only Next.js App Router frontend. Keep domain logic in cohesive backend modules and deploy workers separately through Docker Compose. This gives the initial deployment clear scaling boundaries without multiplying independently operated services.

```text
Browser
  └── Next.js (JavaScript .js files; App Router)
        └── versioned REST API + SSE job events
              └── FastAPI API
                    ├── PostgreSQL: users, sources, jobs, transcripts, clips, exports
                    ├── Redis + Celery: durable asynchronous task dispatch
                    ├── media worker: authorized ingestion, probing, audio extraction
                    ├── AI worker: ASR, transcript preparation, LLM analysis/selection
                    └── renderer: FFmpeg clip creation, captions, packaging

External GPU host: configurable GPT-OSS HTTP endpoint
Storage: local persistent development volume, behind a storage interface
```

### Processing boundaries

1. API validates a request, checks ownership/limits, creates a persistent job, and queues work. It does not download or render long media in the request process.
2. Ingestion accepts uploads or supported URLs only where access and processing are authorized. URL fetching must defend against SSRF and private-network destinations. No DRM or access-control bypass is supported.
3. Media probing and FFmpeg run with bounded resources, safe argument arrays, timeouts, and controlled temporary paths.
4. ASR produces timestamped segments with language metadata. Transcript chunks preserve source time offsets.
5. The GPT-OSS adapter sends bounded requests and expects schema-validated JSON. The model proposes candidates; Python validates timestamps, durations, duplicates, and bounds before accepting them.
6. Rendering cuts the source with its original synchronized audio, then optionally formats aspect ratio and burns Unicode-capable captions. Processing stages are retryable and persist their outputs/status.
7. The frontend reads actual API state and subscribes to job events. It must show errors and avoid fabricated progress or success states.

### Initial deployment units

Compose should provide `frontend`, `api`, `worker`, `renderer`, `redis`, and `postgres`. GPT-OSS remains an external configurable endpoint; model weights do not belong in application images. The renderer and GPU inference host should be resource-isolated. Start with a local persistent media volume and an interface that can later support S3-compatible storage.

## 3. Identified problems and decisions to resolve in implementation

1. **Empty repository:** nothing is currently runnable; all foundations and conventions must be introduced.
2. **“JavaScript, not JSX” ambiguity:** React components use JSX syntax, but files can remain `.js`; do not add TypeScript or `.tsx` files. Clarify in contributor documentation.
3. **YouTube and source permissions:** URL ingestion must respect source terms, user rights, and access controls. Prefer user uploads or explicitly permitted sources; reject unsupported URLs safely.
4. **Long-running jobs:** processing must be asynchronous and persist state outside the API process, with idempotent stage retries and cancellation checks.
5. **Untrusted LLM output:** enforce a strict Pydantic schema and independently validate each timestamp against duration and configured clip rules. Retry boundedly, then fail explicitly.
6. **Indian-language captions:** validate fonts, shaping, and subtitle rendering for Gujarati and Devanagari in the actual container image; UTF-8 files alone do not guarantee legible output.
7. **Media safety and cost:** set upload, duration, disk, CPU/GPU, subprocess, and concurrency limits; clean temporary artifacts on success, failure, and cancellation.
8. **Authentication scope:** the requested `Users` and ownership checks imply real authentication. Select a practical first deployment model and document secrets/session handling before exposing the service publicly.
9. **“Viral potential” is heuristic:** expose it as a model estimate with its rationale, not as a guarantee or objective performance prediction.
10. **Large requested scope:** implement a small reliable vertical slice first (authorized source → transcript → validated candidates → rendered clips), then expand. Do not mark phases complete based on mocks or placeholder success paths.

## 4. Exact implementation phases

Each phase should update this checklist and README, run only the checks relevant to the implemented behavior, and remain incomplete if those checks fail.

### Phase 1 — Repository baseline and architecture (complete)

- Inspect repository and local guidance.
- Record baseline, architecture, risks, phases, and file-level plan.
- No application runtime exists yet.

### Phase 2 — Docker foundation and backend infrastructure

- Establish Python and Node runtime versions, dependency manifests, lint/format conventions, and environment configuration.
- Add FastAPI app factory, configuration, structured logging, error shape, `/api/v1/health`, PostgreSQL models/migrations, Redis/Celery wiring, and service boundaries.
- Add Compose services and health checks, non-root images, persistent volumes, `.env.example`, and documented local startup.
- Add deterministic infrastructure/API tests and verify service startup where Docker is available.

### Phase 3 — Authorized ingestion and audio extraction

- Add upload and supported-source validation, ownership and size/duration limits, SSRF defenses, media metadata, safe temporary storage, and cleanup.
- Add bounded FFprobe/FFmpeg wrappers using argument arrays and stage-level job persistence.
- Verify with synthetic media fixtures; do not depend on live YouTube access.

### Phase 4 — Transcription

- Add an injectable Faster-Whisper adapter with configurable model/device/compute settings.
- Persist timestamped segments and language metadata; prepare bounded, overlapping transcript chunks while retaining absolute offsets.
- Cover Gujarati, Hindi, English, and mixed-language behavior with deterministic adapter tests and available fixtures.

### Phase 5 — GPT-OSS and candidate selection

- Add an external HTTP client with timeouts, bounded retries, health/config checks, and no model weights in the app image.
- Define Pydantic response models, prompt/chunk versioning, parsing, timestamp/range validation, deduplication, ranking, and explicit insufficient-quality outcomes.
- Mock inference for ordinary tests; test malformed JSON, timeouts, and invalid candidates.

### Phase 6 — Clip rendering and captions

- Add rendering jobs, source-time accurate extraction, configurable aspect ratios, subtitle generation (SRT/ASS), optional captions/branding, and H.264/AAC exports.
- Package and verify fonts and text shaping for Gujarati/Devanagari in the renderer image.
- Test synthetic clips, audio/video duration/synchronization, Unicode subtitle assets, and FFmpeg failure handling.

### Phase 7 — Frontend and live job updates

- Add JavaScript-only Next.js App Router pages for dashboard/create, job progress, projects/clips, editor, and settings as supported by implemented APIs.
- Centralize API calls, handle loading/empty/error states, show only server-backed status, and consume SSE events with reconnect behavior.
- Add responsive UI and component/e2e coverage for implemented user flows.

### Phase 8 — Security, recovery, and production hardening

- Complete authentication/authorization and ownership enforcement, rate limiting, safe download/export handling, cancellation, idempotency, retry policy, retention, and audit-friendly logs.
- Review secrets, container privileges, resource limits, dependency pinning, and failure paths.
- Add tests for authorization, worker restart/recovery, cancellation, and cleanup.

### Phase 9 — Build and integration verification

- Build production images and start the complete Compose stack.
- Verify PostgreSQL persistence, Redis/Celery execution, API/frontend connectivity, external LLM configuration, and end-to-end processing using synthetic/authorized fixtures.
- Run the full deterministic suite and report any unavailable external/GPU checks separately; do not claim completion while required checks fail.

## 5. File-level roadmap

Paths below are planned locations, not files that already exist. Keep modules focused and add files when their phase is reached.

```text
README.md
.env.example
.dockerignore
docker-compose.yml
frontend/
  Dockerfile
  package.json
  next.config.js
  app/                       # route pages/layouts in .js files
  components/                # reusable UI components
  lib/api.js                 # centralized API client
  tests/                     # frontend tests
backend/
  Dockerfile
  pyproject.toml
  alembic.ini
  alembic/versions/
  app/
    main.py                  # FastAPI app factory/entry point
    core/                    # configuration, logging, errors, security
    api/v1/                  # versioned route handlers and schemas
    db/                      # session, models, migrations integration
    jobs/                    # orchestration, state transitions, events
    services/                # ingestion, probe, ASR, LLM, selection
    media/                   # safe FFmpeg helpers, subtitles, rendering
    workers/                 # Celery app and task entry points
  tests/                     # unit/API/integration tests and fixtures
renderer/
  Dockerfile                 # isolated FFmpeg/font runtime, if distinct image needed
docs/
  architecture-and-plan.md
```

Avoid adding empty scaffolding for every future module up front. Introduce each path with its phase and working behavior. If the renderer is initially the same image as the worker, document that and split it only when resource isolation requires it.

## 6. Implementation status after initial build pass

- Repository inspection and architecture plan: complete; original root was empty.
- Current implementation: Docker Compose services, FastAPI routes, SQLAlchemy models, Alembic initial schema, Celery job processing, yt-dlp URL ingestion, uploads, FFmpeg audio/video tools, Faster-Whisper adapter, bounded transcript-window LLM analysis, timestamp validation/ranking, subtitles, clip downloads/ZIP export, and a JavaScript Next.js create/progress/results screen are present.
- Not complete: authentication/authorization and per-user ownership, migration evolution, robust idempotency and stage recovery, frontend editor/projects/settings, smart speaker crop, rate limiting, retention cleanup, and full test coverage. Clip-specific rerender and background ZIP export are implemented at a basic level.
- Verification: `docker compose config --quiet` passed. Docker image build could not start because the Docker daemon pipe was unavailable. The host Python launcher was inaccessible, and npm dependencies are not installed, so Python tests and frontend build could not run.
- Deployment limitation: API currently uses a fixed local owner and has no authentication. Do not expose this deployment publicly or use it for multiple users until Phase 8 is complete.
