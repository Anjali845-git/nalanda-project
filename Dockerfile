# The office website (web/) and its API (api/) in one image.
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app/api
COPY api/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY classifier.py /app/
COPY api/ngis ./ngis
COPY api/sql ./sql
COPY --from=web /web/dist /app/web/dist
RUN useradd --create-home ngis && mkdir data && chown ngis data
USER ngis
CMD ["sh", "-c", "exec uvicorn ngis.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
