FROM node:26.13.1-trixie-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13.18-slim-trixie AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r backend/requirements.txt \
    && groupadd --gid 10001 printhoarder \
    && useradd --uid 10001 --gid 10001 --no-create-home printhoarder \
    && install -d -m 0750 -o 10001 -g 10001 /var/lib/printhoarder/catalog /var/lib/printhoarder/models
COPY backend/ backend/
COPY --from=frontend-build /build/frontend/dist/ frontend/dist/

ENV PRINTHOARDER_DATA_DIR=/var/lib/printhoarder/catalog \
    PRINTHOARDER_STORAGE_DIR=/var/lib/printhoarder/models
USER 10001:10001
EXPOSE 8000
CMD ["sh", "-ec", "python -m alembic -c backend/alembic.ini upgrade head && exec python -m uvicorn --app-dir backend printhoarder.web:create_web_app --factory --host 0.0.0.0 --port 8000 --no-access-log"]
