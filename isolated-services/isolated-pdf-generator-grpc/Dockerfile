FROM python:3.10

# Set the working directory in the container
WORKDIR /app

# set environment variables
ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1

COPY ./requirements.txt .

# Install FastAPI and any other required packages
RUN pip install -r requirements.txt

COPY . .


CMD ["python", "app/server.py"]