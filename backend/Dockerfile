# Build from the repository root: docker build -f backend/Dockerfile .
FROM python:3.12-slim
WORKDIR /app/backend
COPY backend/requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY backend/ ./
RUN pip install --no-cache-dir --no-deps -e .
COPY demo/ /app/demo/
RUN useradd --create-home evalforge && mkdir /app/reports && chown evalforge /app/reports
USER evalforge
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1 EVALFORGE_HOST=0.0.0.0
CMD ["python", "-m", "evalforge.api.app"]
