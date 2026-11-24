# v0.1.0 acceptance criteria

Target release, not completed tests.

- Docker Compose starts on a Dockge-compatible host; documented configurable persistent storage.
- Browser interface has dashboard, library, import, review and settings; responsive grid/list, light/dark/system themes.
- Single and multiple drag-and-drop imports for supported STL, 3MF and OBJ cases; invalid or unsupported files fail safely with useful errors.
- Original bytes and metadata preserved, including 3MF slicer settings; exact SHA-256 duplicates reported, not silently discarded.
- Automatic thumbnails using CPU-compatible processing; interactive rotate/zoom viewer, graceful fallback without suitable graphics.
- Manual rename validates cross-platform names, handles collisions without overwriting, preserves original filename and bytes.
- Search by original/current filename and display name; metadata extraction reports unknowns honestly.
- Restart preserves library, settings and model files; storage failures are reported and recoverable.
- Core works without AI or internet after installation; no external transfers by default.
- Tests cover malformed uploads, path traversal, duplicate files, filename collisions, interrupted writes and restart persistence.
- Document known format/graphics/OS limitations and deployment security boundaries.

First vertical slice: import a small synthetic STL, show catalog entry, rename, search, verify byte hash and restart persistence. Then complete previews and other release criteria. Do not mark release complete before testing.
