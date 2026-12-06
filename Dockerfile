FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml requirements.txt ./
RUN pip install --no-cache-dir -e .

COPY src ./src
COPY web ./web

EXPOSE 8000
CMD ["uvicorn", "video_demo_studio.api:app", "--host", "0.0.0.0", "--port", "8000"]
