# The API, for Railway (railway.json) and anything else that runs containers. Render uses render.yaml instead.
#   docker build -t basketball-api . && docker run -p 8000:8000 basketball-api
FROM python:3.12-slim
WORKDIR /app
# One processor's worth of work at a time, so more threads only cost memory
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir --root-user-action=ignore -r backend/requirements.txt
COPY basketball_sim basketball_sim
COPY backend backend
COPY data data
# exec: the server itself has to hear that it must stop, to save live games first
CMD ["sh", "-c", "exec python -m uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
