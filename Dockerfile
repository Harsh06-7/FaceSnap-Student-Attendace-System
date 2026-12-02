FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FACESNAP_DATA_DIR=/data

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        cmake \
        libopenblas-dev \
        liblapack-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY Requirements.txt .
RUN pip install --no-cache-dir -r Requirements.txt

COPY main.py .
COPY templates ./templates
COPY static ./static

RUN useradd --system --uid 10001 facesnap \
    && mkdir -p /data/student_images \
    && chown -R facesnap:facesnap /app /data

USER facesnap
EXPOSE 5000
VOLUME ["/data"]

CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1", "--threads", "4", "--timeout", "120", "main:app"]
