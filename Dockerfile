FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV CHRONOMED_DB=/data/chronomed.db

WORKDIR /app

COPY backend ./backend
COPY mobile ./mobile

RUN mkdir -p /data

EXPOSE 8000

CMD ["python", "backend/server.py"]
