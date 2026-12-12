FROM node:22-slim

ENV NODE_ENV=production
WORKDIR /worker

COPY package.json package-lock.json ./
RUN npm ci --omit=dev

COPY worker.js ./
CMD ["node", "worker.js"]
