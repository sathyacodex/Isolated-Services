## Install Dependencies

### Server

cd server
npm install

## Install Dependencies

### Client

cd client
npm install



Create HTTPS Certificates (Required)

WebRTC requires a secure context (HTTPS).

Certificates must be created inside: server

cd server
mkdir certs

openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout certs/key.pem \
  -out certs/cert.pem \
  -days 365 \
  -subj "/CN=localhost"


Start the Application
Start Server


cd server
npm start


Server will start at:

https://localhost:3000