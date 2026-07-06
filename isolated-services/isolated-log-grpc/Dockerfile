FROM python:3.10-slim

WORKDIR /app

ENV PYTHONPATH=/app

# COPY ./requirements.txt .
COPY requirements.txt . 

RUN pip install -r requirements.txt

COPY . .

CMD ["python", "app/server.py"]
