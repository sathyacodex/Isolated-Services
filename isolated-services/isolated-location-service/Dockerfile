FROM python:3.10-slim

WORKDIR /app

ENV PYTHONPATH=/app

# Install deps first
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code (including proto files)
COPY . .


CMD ["python", "app/server.py"]
