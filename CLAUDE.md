# CLAUDE.md

This file provides guidance to Claude Code when working with this repository.

## Project Overview

MCP (Model Context Protocol) server for Intervals.icu — provides up to 74 tools, 4 resources, and 9 prompts for accessing training data, wellness metrics, and performance analysis through Claude and other LLMs. The default `INTERVALS_ICU_DELETE_MODE=safe` registers 71 tools; `full` registers all 74, `none` registers 65.

- **Language**: Python 3.11+
- **Framework**: FastMCP
- **API Client**: httpx (async)
- **Validation**: Pydantic v2
- **Auth**: pydantic-settings + `.env`

## Fork Status

This repository (`yokuha/intervals-icu-mcp`) is an independent fork. Upstream (`hhopke/intervals-icu-mcp`) announced its retirement in hhopke/intervals-icu-mcp#214 (2026-11-22) and is archived. **Ignore upstream completely:** do not fetch from it, compare against it, merge from it, or open PRs or issues there. `main` of this fork is the only base.

Workflow for a change:
1. Work on a feature branch off `main`.
2. Run `make can-release`, then the maintainer tests the change locally (Claude Desktop's local connector).
3. After the maintainer's OK, merge the branch into `main` locally (a merge commit is fine) and push `main`.
4. Deploying is the maintainer's job: they merge `main` into `deploy` and push it, which redeploys the VPS (see `deploy/README.md`). Never push `deploy`.
5. Releases bundle what has landed on `main` (see Releases).

## Development Commands

```bash
make install          # Install dependencies
make auth             # Set up Intervals.icu credentials (.env)
make run              # Run the MCP server
make test             # Run tests
make test/athlete     # Run tests matching "athlete"
make test/verbose     # Verbose test output
make lint             # Lint (ruff + pyright)
make format           # Auto-format code
make can-release      # Full pre-release check (same as CI)
make docker/build     # Build Docker image
make docker/run       # Run Docker container
```

## Architecture (Quick Reference)

| Component | File | Role |
|---|---|---|
| Server | `server.py` | Entry point, registers tools/resources/prompts |
| Middleware | `middleware.py` | Validates config, injects `ICUConfig` into context |
| Client | `client.py` | Async HTTP client (Basic Auth, 30s timeout) |
| Auth | `auth.py` | Loads credentials from `.env` |
| Response | `response_builder.py` | Consistent JSON structure (data/analysis/metadata) |
| Models | `models.py` | Pydantic models for API responses |
| DFA a1 | `dfa.py` | DFA a1, SD and artifacts from RR intervals (numpy); uploaded by `tools/_rr_dfa.py` if the athlete has created the three custom streams |
| Workout syntax | `workout_syntax.py` | Intervals.icu workout DSL reference for LLMs |
| Tools | `tools/` | 13 tool modules (see below) |

**For detailed architecture**: see `docs/architecture.md`

### Tool Categories

1. `activities.py` — Query/manage activities
2. `activity_analysis.py` — Streams, stream window stats, intervals (read and set), best efforts
3. `activity_messages.py` — Notes/comments on activities
4. `athlete.py` — Profile, athlete notes, fitness metrics (CTL/ATL/TSB)
5. `wellness.py` — HRV, sleep, recovery
6. `events.py` — Calendar queries
7. `event_management.py` — Create/update/delete events
8. `performance.py` — Power/HR/pace curves
9. `curves.py` — HR and pace curve analysis
10. `workout_library.py` — Browse, create, and delete folders and plans; create/update/delete library workouts
11. `gear.py` — Manage gear and reminders
12. `sport_settings.py` — FTP, FTHR, pace thresholds
13. `custom_items.py` — Charts, custom fields, zones, etc.

## Code Style

- **Ruff** for linting and formatting
- Line length: 100 characters
- Target: Python 3.11+
- Allow unused imports in `__init__.py` files
- Run `make format` to auto-fix style issues

## Type Checking

- **Pyright** with basic type checking mode
- Strict mode only for `src/` directory
- Run `make lint` or `uv run pyright`

## Testing

Tests use pytest + pytest-asyncio with `respx` for HTTP mocking.

**For testing conventions and examples**: see `docs/testing.md`

## Further Documentation

- `docs/architecture.md` — Detailed architecture and design decisions
- `docs/tools.md` — Reference for all registered tools (and the Delete Safety Mode spec)
- `docs/examples.md` — Usage examples
- `docs/testing.md` — Testing conventions
- `docs/chatgpt-connector.md` — ChatGPT custom-connector setup walkthrough

### README discipline

**Keep README.md under 300 lines.** It is the front door for new users — onboarding, install, basic config, links out. Reference material (full tool inventory, deep architectural notes, exhaustive examples) belongs in `docs/`, not the README. If a new section grows past ~30 lines and isn't core onboarding, extract it to `docs/` and link from the README. The README has been trimmed before (PR #6) — don't let it bloat back.

## Skills

The following skills are available in `.claude/skills/`:

| Skill | Description |
|---|---|
| `/commit` | Analyze changes and create conventional commits |
| `/add-tool` | Step-by-step workflow for adding new MCP tools |
| `/release-check` | Run pre-release verification and summarize results |
| `/release-write` | Preview the next version and notes, then dispatch the release workflow (see Releases) |

## Verification

**Always run `make can-release` before finishing any feature work.** This runs the full test and lint suite, matching what CI checks on every push.

## Merging

Feature branches are merged into `main` locally; a PR is not required. If a PR on this fork is used, give it a single-line conventional-commit title (≤ ~70 chars), since `pr-title.yml` checks it. Write commit subjects as conventional commits as well.

## Releases

Releases are cut **about four times a year**, on demand, and published to **PyPI as `intervals-icu-mcp-yokuha`** and to the MCP Registry as `io.github.yokuha/intervals-icu-mcp`. There is **no Docker image**. The PyPI name `intervals-icu-mcp` and the tags up to `v5.10.0` belong to upstream; this fork's first release is **`v0.9.0`**. Until the maintainer has set up the PyPI project and trusted publishing for this repo, do not dispatch `publish.yml`.

To cut a release (`/release-write` drives it):
1. **Dispatch** — Actions → Publish Release → Run workflow on `main` (`gh workflow run publish.yml --ref main`, with `-f version=X.Y.Z` for the first release and for 1.0.0). `.github/scripts/next_version.py` computes the version from the commit subjects since the last tag, the tests run, and a **draft** Release is created. Nothing is tagged or published yet.
2. **Publish** — the maintainer edits the notes and publishes the draft (a person's publish; a `GITHUB_TOKEN` publish triggers nothing). That creates the tag and runs the `pypi`, `mcp-registry` and `verify` jobs. Never publish a draft without the maintainer's explicit go-ahead.

The package version comes from the git tag via `hatch-vcs`. `CHANGELOG.md` is frozen at 5.8.0 and kept for history; release notes live in GitHub Releases.

Versioning follows SemVer, read from the conventional-commit subjects (so get the type right): `feat` → minor, anything else → patch, a breaking change (`type!:`) → **major from 1.0.0 on, minor below 1.0.0**. Breaking: removing or renaming a tool or tool parameter, changing config env var semantics, changing which tools register by default, or removing information from a response. Response-shape changes that keep the information (key renames, restructuring, added fields) are `feat`, since LLMs read MCP responses dynamically.

### Breaking changes

Breaking changes are **not collected or deferred**: implement them when needed, after the maintainer agrees, and mark them with `!`. Still prefer a non-breaking fix when one exists (add fields, or accept aliases, e.g. `icu_bulk_create_events` accepts `event_type` as an alias for the API's `type`). Known breaking cleanups worth doing:

- Rename `icu_get_upcoming_workouts` → `icu_get_upcoming_workout_events`, and its response key `workouts` → `events`. The tool returns dated **calendar events** of category `WORKOUT`, but its name reads as workout-library content, and the collision got sharper once the library gained `icu_create_workout` / `icu_update_workout` / `icu_delete_workout` (which take a library `workout_id`, not the event ID this tool returns).

## Important Files

- `.env` — Local credentials (not in git)
- `.env.example` — Template for credentials
- `openapi-spec.json` — Intervals.icu API specification. Kept up to date automatically via `.github/workflows/update-openapi.yml` (or run `curl -s https://intervals.icu/api/v1/docs > openapi-spec.json` to update locally).
- `uv.lock` — Locked dependencies (commit this)
- `.github/workflows/test.yml` — CI tests
- `.github/workflows/publish.yml` — Cut a release on demand: dispatch creates a draft; publishing it releases to PyPI + MCP Registry
- `deploy/` — VPS deployment from the `deploy` branch
- `.github/workflows/pr-title.yml` — Enforces conventional-commit PR titles
