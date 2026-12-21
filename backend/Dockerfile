FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-core libfribidi0 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt && pip check && mkdir /app/storage && chown 65534 /app/storage
COPY requirements-push.txt ./
RUN pip install --no-cache-dir -r requirements-push.txt -r requirements.txt && pip check
COPY . .
USER 65534
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8087"]
