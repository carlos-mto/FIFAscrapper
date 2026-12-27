FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py web.html pyproject.toml ./
COPY tests ./tests

RUN mkdir /data && chown 1000:1000 /data
WORKDIR /data
USER 1000:1000
