FROM python:3.11-slim

WORKDIR /app

ARG BUILD_DATE
ARG GIT_SHA
LABEL build_date=$BUILD_DATE git_sha=$GIT_SHA service=jobsmaticai-api

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
