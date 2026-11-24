# Roadmap

Milestones are targets, not promises of implemented functionality.

| Version | Scope |
|---|---|
| 0.1 | Foundation: Docker/Dockge, uploads, safe storage, SQLite library, manual naming, search, exact duplicates, basic metadata, thumbnails and interactive viewer |
| 0.2 | Visualization, compatibility and performance improvements |
| 0.3 | Optional AI: configurable local/remote provider, multi-angle analysis, suggested filenames with approval |
| 0.4 | Advanced organization: categories, tags, bulk operations, NAS scanning and related parts |
| 0.5 | Source intelligence: provenance, creator/license tracking, permitted online search, candidate review and geometry comparison |
| 0.6 | Standalone Windows, macOS and Linux packaging; portable libraries; potential remote desktop client |
| 0.7 | Browser integration for capturing download provenance |
| 1.0 | Stable public release after testing, security, backups, documentation, licensing and name clearance |

## First slice
Upload an STL, store original bytes, display a library entry, safely rename it, search it and verify persistence after restart. Add preview/viewer and other formats incrementally within v0.1.0.

## Out of scope for now
AI server setup, external searches, browser extensions, automatic filesystem scanning, cloud providers, installers and public release. No automatic destructive file operations.
