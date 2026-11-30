FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY requirements.txt /app/requirements.txt
COPY requirements-auto-tagging.txt /app/requirements-auto-tagging.txt
RUN pip install --no-cache-dir -r /app/requirements-auto-tagging.txt

COPY common/poetry_common /app/poetry_common
COPY services/auto_tagging_service/app /app/app

CMD ["python", "-m", "app.consumer"]
