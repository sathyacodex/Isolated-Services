FROM node:20-alpine

# WHY WORKDIR?
# creates /app inside container and runs everything there
WORKDIR /app

# copy only server first (faster build cache)
COPY server/package*.json ./server/

RUN cd server && npm install

# copy full project
COPY . .

EXPOSE 3000

CMD ["node", "server/server.js"]
