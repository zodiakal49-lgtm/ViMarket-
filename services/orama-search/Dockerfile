FROM node:22-slim

ENV NODE_ENV=production
WORKDIR /orama

COPY package.json package-lock.json ./
RUN npm ci --omit=dev

COPY server.js ./
EXPOSE 8710
CMD ["node", "server.js"]
