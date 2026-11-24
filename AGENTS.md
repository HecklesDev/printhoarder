# PrintHoarder agent instructions

Scope: work ONLY in HecklesDev/printhoarder. Do not inspect or modify other repositories or organizations. Never change repository visibility, publish releases, change permissions, or force-push without explicit owner approval.

Before changes, read README.md, PROJECT_STATUS.md, ROADMAP.md, ARCHITECTURE.md and relevant tests. Check branch and working tree. Preserve existing work. Use focused branches and commits; avoid unrelated changes. Update PROJECT_STATUS.md and CHANGELOG.md with actual results, tests, limitations and next steps before ending a session. Never claim untested functionality works.

## Non-negotiable design rules
- Local-first, offline core; AI is optional and failure cannot block manual organization.
- No mandatory cloud, subscription, account, telemetry, dedicated GPU or NVIDIA dependency.
- Docker-first, not Docker-dependent. Design for Windows, macOS (Apple Silicon and Intel subject to support testing), Linux, x86-64 and ARM64 where feasible. Document actual compatibility; provide CPU fallbacks.
- Use portable paths and safe cross-platform filenames; avoid hardcoded host paths.
- Preserve file bytes, original name, embedded metadata and slicer settings. Never overwrite collisions or silently delete originals. Treat uploads and archive contents as untrusted.
- Never fabricate source, creator or license; record evidence and uncertainty.
- No external model/image uploads without explicit consent. Do not bypass website access restrictions.
- Keep secrets, private models, runtime databases, generated previews and logs out of Git. Use only synthetic or explicitly licensed fixtures.
- Prefer simple, modular implementations; do not expand the agreed milestone without approval.

## Current task boundary
v0.1.0 foundation only. AI server hardware is not ready; integration deferred. No online source matching, NAS crawling or desktop installers yet. Implement a small end-to-end workflow first, then expand to the agreed release acceptance criteria. See docs/acceptance.md.
