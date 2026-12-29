# Static frontend assets are architecture-independent. Build natively to avoid
# running Node/npm under QEMU when producing the ARM64 runtime image.
FROM --platform=$BUILDPLATFORM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python FastAPI runtime
FROM python:3.11-slim
WORKDIR /app
LABEL org.opencontainers.image.version="2.4.3" \
      org.opencontainers.image.source="https://github.com/Hupeng12138-Sys/muwhale"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data \
    TZ=Asia/Shanghai \
    Q302_BIND=0.0.0.0 \
    Q302_STRM_DIR=/app/strm

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY LICENSE ./LICENSE
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

VOLUME ["/app/data"]
EXPOSE 8090 8099 8100

CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8090"]
