# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository scope
- The active application repository is `kanban/` under the workspace root.
- This repo contains two runnable FastAPI services:
  - Main service: `app.main:app`
  - Git webhook gateway: `git_webhook_gateway.app.main:app`

## Common commands
Run commands from `kanban/`.

### Install dependencies
```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt
```

### Database migrations
```bash
alembic upgrade head
```

### Run services locally
Main service on port 8100:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8100
```

Git webhook gateway on port 8000:
```bash
uvicorn git_webhook_gateway.app.main:app --host 0.0.0.0 --port 8000
```

When running locally, the README uses `PYTHONPATH` pointed at the repo root and separate config files:
- main service config: `config/settings.yaml`
- gateway config: `git_webhook_gateway/config/settings.yaml`

### Docker compose
Start both services:
```bash
docker compose -f deploy/docker-compose.full.yml up -d --build
```

Stop both services:
```bash
docker compose -f deploy/docker-compose.full.yml down
```

### Tests
Run the full suite:
```bash
pytest
```

Run a single test file:
```bash
pytest tests/test_git_webhook_gateway.py
```

Run a single test case:
```bash
pytest tests/test_git_webhook_gateway.py::test_build_commit_events_outputs_new_structure
```

## High-level architecture

### 1. Main service responsibilities
The main FastAPI app is assembled in `app/main.py` and `app/api/__init__.py`.

It is responsible for:
- ingesting normalized commit events
- ingesting and consuming AI code events
- matching AI-generated lines back to commits
- serving query APIs for leaderboards, metrics, reports, commits, projects, BI, auth, labels, and skills

Important runtime detail:
- `app/main.py` builds the production app with `create_app(require_auth=True)`, so auth middleware is enabled by default.
- `app/lifecycle.py` starts background runtime pieces during app lifespan: APScheduler jobs and the optional Kafka consumer runner for shared code events.

### 2. Git webhook gateway responsibilities
The gateway is a separate lightweight FastAPI app in `git_webhook_gateway/app/main.py`.

The webhook flow is centered in `git_webhook_gateway/app/api/webhooks.py` and `git_webhook_gateway/app/services/event_builder.py`:
- validate GitLab Push Hook headers and token
- match the pushed repo against configured repos
- resolve commit SHAs, including compare-based expansion when needed
- call the main service `/api/v1/commits/exists` endpoint to pre-deduplicate commits before pulling full diffs
- fetch commit metadata and diffs from GitLab
- filter ignored paths and skip merge/cherry-pick style commits
- publish normalized commit events downstream

This service exists to translate GitLab webhook payloads into the normalized event format the main service understands.

### 3. Commit ingest and metrics pipeline
The main commit pipeline spans several layers:

1. `app/domain/commit_ingest/service.py`
   - converts normalized `CommitEventPayload` objects into internal commit stat payloads
   - resolves repo and user identities
   - normalizes diffs, counts effective added lines, and builds patch fingerprints

2. `app/domain/processor/service.py`
   - persists `CommitStat` rows
   - performs deduplication by both `commit_url` and `(repo_id, patch_fingerprint)`
   - updates `DailyStat` aggregates as commits are inserted
   - triggers AI matching for newly inserted commits with diff content

3. `app/domain/ai_code_matching/matcher.py`
   - groups commits by `(user_id, repo_url)`
   - queries candidate AI code lines in a time window
   - matches normalized added lines from commits against stored AI-generated lines
   - updates AI record status based on match coverage

A good mental model is: GitLab webhook -> normalized commit event -> commit ingest -> commit stats/daily stats -> AI line matching -> query APIs.

### 4. AI code event runtime
AI code events are handled through `app/domain/ai_code_events/`.

Notable runtime behavior in `app/domain/ai_code_events/kafka_runtime.py`:
- the app can publish and consume shared code events through Kafka when enabled in config
- consumer threads run in the main app lifespan
- AI code content is filtered before persistence
- failed Kafka messages are archived to disk for later inspection

### 5. Query/API layer
Routers live under `app/api/` and delegate business logic into `app/domain/*` services and queries.

A few important patterns:
- `app/api/dependencies.py` provides the SQLAlchemy session dependency and current-user/admin guards.
- `app/api/routes.py` contains a large portion of project/repo/user-facing query endpoints.
- `app/api/commit_ingest.py` exposes `/api/v1/commits/exists`, which the gateway uses for pre-deduplication.

When changing API behavior, trace both the router and the corresponding domain service/query module.

### 6. Data model
The SQLAlchemy models are centralized in `app/core/models.py`.

Key entities include:
- `Repo`, `User`, `Department`
- `CommitStat`, `DailyStat`
- `AICodeRecord`, `AICodeLine`
- `AuthSession`
- `Skill`, `Label`, `SkillLabel`, `ProjectLabel`

For schema changes, update models and Alembic migrations together.

### 7. Configuration model
The main service configuration is loaded from YAML in `app/core/config.py`.

Important split:
- main service config: `config/settings.yaml`
- gateway config: `git_webhook_gateway/config/settings.yaml`

The main config includes sections for database, app, logging, AI cleanup, Feishu, Kafka, and MinIO.
The DB engine/session factory are defined in `app/core/db.py`.

### 8. Skills package storage
Skill package upload/download is backed by MinIO in `app/domain/skills/storage.py`.
If a task touches skill package delivery, check both the API layer and MinIO-backed storage behavior.

## Testing notes
- Tests live under `tests/`.
- `tests/conftest.py` inserts the repo root into `sys.path` so tests can import `app.*` directly.
- Many tests use SQLite databases for isolation. Some tests create `test_*.db` files in the repo root, while others use `tmp_path`.
  Be aware of leftover SQLite files when running tests repeatedly.

## Project layout cues
These directories are the main ones worth knowing before making changes:
- `app/` - main service API, domain logic, core config/db/models
- `git_webhook_gateway/` - standalone webhook gateway service
- `tests/` - pytest suite
- `alembic/` - database migrations
- `config/` - runtime config for the main service
- `deploy/` - docker compose deployment files

## Working conventions derived from the repo
- There is no authoritative lint/format command configured in `pyproject.toml`; do not invent one in future edits.
- Prefer documenting and following actual runtime commands from `README.md` and deployment docs rather than adding generic workflow advice.
