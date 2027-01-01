# Container for Google Cloud Run (also works locally with Docker).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend backend
COPY frontend frontend
COPY ml/models ml/models

# Verify at build time that the saved model loads and predicts cleanly in this image.
RUN python -c "from backend.services.box_office_estimator import WeekendModel; from backend.services.model_features import MovieFeatureInput; m = WeekendModel.load(); assert m.is_loaded, m.version; m.predict(MovieFeatureInput(preview_gross_usd=10_000_000))"

EXPOSE 8080

# Cloud Run tells the app which port to use via $PORT (8080 by default).
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
