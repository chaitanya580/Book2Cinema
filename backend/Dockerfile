# Book2Cinema API + worker image. The same image runs both processes on Render:
#   web:    uvicorn app.main:app --host 0.0.0.0 --port $PORT
#   worker: python -m app.worker
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

# ffmpeg (with libass for subtitles), espeak-ng (demo TTS) and DejaVu fonts (demo frames, burned subtitles)
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg espeak-ng fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app ./app

RUN useradd --create-home --uid 10001 b2c && mkdir -p /app/data && chown -R b2c /app/data
USER b2c

ENV PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
