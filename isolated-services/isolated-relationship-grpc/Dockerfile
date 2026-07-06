FROM python:3.10-slim

WORKDIR /app

ARG VERSION=0.0.1
ENV VERSION=${VERSION}
ENV PYTHONPATH=/app

# COPY ./requirements.txt .
COPY requirements.txt . 

RUN pip install -r requirements.txt

COPY . .

CMD ["python", "app/server.py"]
