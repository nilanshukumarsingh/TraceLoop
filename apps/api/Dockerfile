FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends gcc libgomp1 && rm -rf /var/lib/apt/lists/*

COPY packages/ml /app/packages/ml
COPY apps/api /app/apps/api
COPY data /app/data

RUN pip install --no-cache-dir -e /app/packages/ml -e /app/apps/api

WORKDIR /app/apps/api

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
