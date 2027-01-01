FROM python:3.12-slim AS backend
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --timeout 90 --no-cache-dir pip==26.3.1 && pip install --timeout 90 --no-cache-dir -r requirements.txt && useradd --create-home taskflow
COPY app/ app/
COPY worker.py ./
COPY static/ static/
COPY migrations/ migrations/
COPY tests/ tests/
COPY alembic.ini wsgi.py ./
USER taskflow
EXPOSE 8080
CMD ["gunicorn", "--workers", "2", "--bind", "0.0.0.0:8080", "wsgi:app"]
