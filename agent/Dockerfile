FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    openssl libmupdf-dev gcc libsqlcipher-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN playwright install chromium --with-deps

COPY app/ ./app/

EXPOSE 7432

CMD ["python", "-m", "uvicorn", "app.main:app", \
     "--host", "127.0.0.1", "--port", "7432", \
     "--ssl-keyfile", "/root/.jobsmaticai/certs/server.key", \
     "--ssl-certfile", "/root/.jobsmaticai/certs/server.crt"]
