FROM python:3.10-slim

WORKDIR /app

ENV PYTHONPATH=/app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# COPY ./requirements.txt .
COPY requirements.txt . 

RUN uv pip install --system -r requirements.txt

COPY . .

CMD ["python", "app/server.py"]
