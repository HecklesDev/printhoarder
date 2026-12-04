# Tests
Run `python -m pytest` from the repository root using the project virtual environment and the pinned development dependencies. Backend tests use temporary databases and synthetic records. Use synthetic or explicitly licensed fixtures only.

To reproduce the process-crash test, build the checkout with `docker build -t printhoarder-crash-test:local .`, then run `python tests/docker_import_crash.py printhoarder-crash-test:local`. The test starts a uniquely named container with disposable catalog and model volumes. It pauses a synthetic import after the file sync, kills the server before the catalog commit, restarts it, retries the upload, and checks the download and storage contents. It removes the test container and its volumes on exit.
