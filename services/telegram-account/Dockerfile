# A company's Telegram account answered by its agents (README.md). Only this folder goes into the image.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 bridge && mkdir /data && chown bridge /data && chmod 700 /data
# ffmpeg: voice messages to MP3, frames and sound from videos (only with the company's OPENROUTER_API_KEY)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY bridge.py .
USER bridge
VOLUME ["/data"]
ENTRYPOINT ["python", "bridge.py"]
