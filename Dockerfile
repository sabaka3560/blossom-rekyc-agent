# Blossom (re-KYC agent suite) · container for the EC2 test deployment in ap-south-1
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server ./server
COPY web ./web
COPY scripts ./scripts
COPY tests ./tests
# fresh synthetic data on every container start (simulated sources, labelled)
CMD ["sh", "-c", "python -m server.generate && python -m uvicorn server.main:app --host 0.0.0.0 --port 8000"]
