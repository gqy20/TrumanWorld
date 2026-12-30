# Repository Guidelines

## Project Structure & Module Organization
`backend/` contains the FastAPI service, simulation core, persistence layer, and Alembic migrations. Main application code lives under `backend/app/` with feature areas such as `api/`, `agent/`, `sim/`, `store/`, and `infra/`. Backend tests live in `backend/tests/`. `frontend/` contains the Next.js 16 director console; route files are under `frontend/app/`. `agents/` stores agent-facing configuration and prompts, while `docs/` holds product and architecture notes.

## Build, Test, and Development Commands
Use `uv` for Python environments, dependencies, and commands. The Python project and lockfile are in `backend/`. From that directory use `uv sync`, `uv add`, and `uv run` (for example, `uv run pytest -q`). Use `pnpm` in `frontend/`. Unreal Editor and Blender scripts run in their bundled interpreters.

Run `make help` from the repo root. Use existing Make targets for routine builds, runs, tests and final acceptance. Use lower-level commands for diagnostics, dependency updates or tasks without a target. Add repeatable workflows in `make/*.mk` with a phony target, inline `##` help, a regression check and matching documentation. Keep recipes usable from native Windows GNU Make and Linux. Reuse the same targets in CI.

Manage studies with the `town-*` targets in `make/experiments.mk`. Keep orchestration in tested Python code. Do not replace the scheduler, status, budget, reporting or audit targets with PowerShell loops or inline scripts. Preview paid runs with `make town-plan`. Preserve interrupted trials, locks and unsettled reservations. See [batch studies](docs/engineering/UNREAL_AUTOMATION.md#批量实验).

- `make ue-build`, `make ue-play`, `make ue-test`, `make ue-showcase`: build, play, test or record the editor demo.
- `make acceptance-local`: run CI and UE verification against a temporary PostgreSQL cluster. Set `PG_BIN` if necessary. See [development](docs/engineering/DEVELOPMENT.md).

- `make install`: install backend dependencies with `uv` and frontend dependencies with `pnpm`.
- `make hooks-install`: install the repository pre-commit and pre-push hooks for this clone.
- `make backend-dev`: run the FastAPI server with reload on `http://127.0.0.1:18080`.
- `make frontend-dev`: start the Next.js dev server on `http://127.0.0.1:13000`.
- `make migrate`: apply Alembic migrations.
- `make lint`: run backend and frontend lint and type checks.
- `make format`: run `ruff format` on backend code.
- `make backend-test`: run backend `pytest` excluding `integration` tests.
- `make backend-integration-test`: run backend tests marked `integration`.
- `make test`: run backend fast tests, frontend Jest, engineering and UE tooling tests.
- `make ci`: run the same quality, test, and frontend build checks used by CI.
- `make pre-commit`: run repository pre-commit hooks across all files.
- `make pre-push`: run repository pre-push hooks across all files.

For frontend dependency and script workflows, use `pnpm` in `frontend/`. For frontend-only checks, use `make frontend-lint`, `make frontend-test`, or `make frontend-build`. Do not add or update `package-lock.json`; keep `frontend/pnpm-lock.yaml` as the frontend lockfile.

## Coding Style & Naming Conventions
Python targets 3.13+, uses 4-space indentation, and is formatted by Ruff with a 100-character line limit. Keep backend modules `snake_case`, classes `PascalCase`, and constants `UPPER_SNAKE_CASE`. TypeScript/React code in `frontend/` uses 2-space indentation, component names in `PascalCase`, and route files following Next.js App Router conventions such as `app/page.tsx` and `app/layout.tsx`.

## Testing Guidelines

Pin wall clocks for date-dependent assertions and advance the clock explicitly. Seed randomized tests per case. Use mock transports or fake SDKs for third-party calls. Never load real model credentials or run paid diagnostics in normal tests or CI. Keep integration database identifiers unique and use monotonic time for real deadlines.
Backend tests use `pytest` with `pytest-asyncio`; name files `test_*.py` and keep test names behavior-focused, for example `test_get_agent_returns_404_when_agent_missing`. Add tests alongside backend changes, especially for API endpoints, repositories, and simulation behavior. Frontend tests use Jest + @testing-library/react; test files live in `__tests__/` directories alongside source modules. Run `make frontend-test` after UI changes.

## Commit & Pull Request Guidelines
Use Conventional Commits for all commit messages:

```text
type(scope): concise imperative subject
```

Use common types such as `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `build`, and `ci`. Include a short scope when it clarifies the affected area, for example `feat(api): add timeline filters`, `fix(frontend): handle empty run lists`, or `docs(repo): document commit format`. Omit the scope only when the change is truly cross-cutting, for example `chore: update dependencies`. Use `type(scope)!:` or a `BREAKING CHANGE:` footer for breaking changes. Keep each commit focused on one logical change.

Pull requests should include a short summary, linked issue or task, commands run (`make test`, `make lint`, `pnpm lint`), and screenshots for visible frontend changes. Note any schema, env, or migration impact explicitly.

## Security & Configuration Tips
Start from `.env.example` and keep secrets in a local `.env` only. Do not commit generated files from `.venv/`, caches, or local database state. Run `make pre-commit` before opening a PR to catch formatting, YAML/TOML, and merge-conflict issues early.

## Documentation Guidelines
Use the lightweight `docs/` hierarchy instead of the old flat layout. New feature designs should go under `docs/product/` as `FEATURE_<TOPIC>.md` and be linked from `docs/README.md`. Current implementation and developer-facing notes belong in `docs/engineering/`, operational guides in `docs/operations/`, and scenario/reference material in `docs/references/`.

Update existing guides before adding a document. Keep [priorities](ROADMAP.md), [delivered changes](CHANGELOG.md) and [test evidence](docs/engineering/INTEGRATION_TESTING.md) separate. Link to the owning page instead of copying it. Keep player instructions in [PLAY](docs/PLAY.md), and move superseded plans to `docs/archive/` with their links intact. Run `make docs-check` after changing pages or moving linked files.

## Simulation and Unreal Engine

- On Windows run `make doctor` or `make install` first. Make uses the workspace temp directory. For tools started manually outside Make, dot-source `. ./scripts/dev-env.ps1` in that shell. It scopes temp files, UE automation and Zen to this checkout's ignored `build/`. Use `build/downloads/` for model staging. Keep browser profiles, secrets and installed user data outside the checkout. Never redirect system-wide AppData.
- Use a temporary directory under `build/temp/` for install tests, clean it up after the test, and keep final releases in `dist/`. Preserve raw frames until the corresponding video has been verified and any needed source footage archived. See the [demo storage guide](docs/operations/TOWN_DEMO.md#开发缓存与录制归档).
- Check `make cache-status` and preview `make cache-prune` before applying retention. Never clear build/ wholesale. Use `make ue-encode` for Frame or Motion sequences.

- Before parallel work, verify `git rev-parse --show-toplevel` and `git status -sb`. Main owns UE, tools/unreal, frontend, CI and integration. Use the separate feat/agent-world worktree for backend, agents, scenarios and migrations. Never switch the other window's branch or stage its edits.
- Start each backend iteration from the integrated baseline with `git merge --ff-only main` in a clean backend worktree. If branches diverge, preserve both histories and coordinate integration. Never reset shared work. Use uv for Python and the frontend's pinned pnpm for Node.
- Replace internal interfaces and all their callers, tests and fixtures together. Remove obsolete implementations. For public contracts, agree on rollout and acceptance tests first. Protect persisted data, private information, run isolation and transaction boundaries.
- Follow [collaboration rules](docs/engineering/COLLABORATION.md) and [shared contracts](contracts/README.md). Coordinate public fields, map semantics, actions, logs and shared files in the integration backlog before changing them. Main maintains the shared roadmap and changelog.
- After response model changes run `make contracts-export`. Run `make contracts-check` before integration and again after merging. Report commit IDs, tests and migration impact. Keep private model inputs and memory out of UE and logs.

- Keep Python authoritative for simulation state. Limit model calls to planning, decisions, event reactions and reflection. Routine movement and work/rest execution stay deterministic. Model responses never write world state directly.
- Add rollback tests before changing transaction boundaries. Reuse repository no-commit helpers, keep scenario updates separate from persistence, and test seed rollback independently. Day-boundary telemetry remains best-effort.
- From the repository root after backend setup, use `make ue-check` for full asset regeneration or `make ue-test` for routine verification. UE only presents world state. Do not hand-edit `unreal/TrumanWorldUE/Content/Generated/`. Use stable IDs in `TW_` diagnostics and inspect `unreal/TrumanWorldUE/Saved/Automation/runs/<run-id>/events.jsonl` on failure.
- See the [UE workflow](docs/engineering/UNREAL_AI_NATIVE_WORKFLOW.md) and [automation guide](docs/engineering/UNREAL_AUTOMATION.md). Default to dry runs for paid services and confirm before uploading project assets.
