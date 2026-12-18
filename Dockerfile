FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        libass9 \
        fontconfig \
        fonts-liberation \
    && rm -rf /var/lib/apt/lists/* \
    && fc-cache -fv

WORKDIR /app
COPY generate_video.py .
RUN pip install --no-cache-dir "edge-tts>=6.1.0" "httpx>=0.27" "Pillow>=10"

ENTRYPOINT ["python", "generate_video.py"]
