# Changelog

## Unreleased (v0.1.0)
- Added initial project principles, scope, architecture, roadmap, agent guidance, contribution workflow and acceptance criteria.
- Added directory placeholders and project-specific Git ignore rules.
- Added the Phase 1 FastAPI backend, configurable paths, initial SQLite catalog migration, and read-only health, version, and model APIs.
- Added the React and TypeScript shell with five pages, live connection status, catalog empty states, and persistent system, dark, and light appearance settings.
- Verified Windows startup, four backend tests, Alembic migration and schema checks, the TypeScript/Vite production build, and browser-to-API connectivity in Edge. The test client emits one HTTPX deprecation warning.
- Documented native startup and path configuration. macOS, Linux, ARM64, and Docker/Dockge remain unverified.
- Added single-file ASCII and binary STL import with a 10 MiB limit, byte-preserving local storage, and SHA-256 recording.
- Added filename search and catalog rename with portable filename validation and collision reporting. The migration preserves original filenames and existing records.
- Verified nine backend tests, the frontend production build, and the browser workflow across a backend restart. The project owner confirmed STL import and rename in the local app. Next work in the v0.1 foundation is Docker Compose and Dockge validation.
