FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN VITE_API_URL= VITE_BASE=/ npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.7.2 /uv /usr/local/bin/uv
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 postgresql-client \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev
ENV PATH=/app/backend/.venv/bin:$PATH LOCAL_DIR=/data WEB_DIST=/app/web/dist
# OCR 모델을 이미지에 미리 받아 둔다. 첫 사진 판독이 내려받기를 기다리지 않게 한다.
RUN python -c "from rapidocr import RapidOCR; RapidOCR(params={'Global.log_level': 'critical'})"
COPY backend/ ./
COPY --from=web /web/dist /app/web/dist
COPY deploy/entrypoint.sh /entrypoint.sh
EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
