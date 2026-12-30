FROM python:3.13-slim AS builder

WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/app

COPY --from=builder /install /usr/local
RUN useradd --create-home --uid 10001 appuser

COPY app ./app
COPY src ./src
COPY golden/evaluation_train.csv ./golden/evaluation_train.csv
COPY demo ./demo
COPY migrations ./migrations
COPY alembic.ini ./alembic.ini

USER appuser
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers"]
