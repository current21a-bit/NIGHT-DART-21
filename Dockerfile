FROM node:20-bookworm-slim

RUN apt-get update \
  && apt-get install -y --no-install-recommends ffmpeg fonts-freefont-ttf ca-certificates \
  && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY package.json server.js ./
COPY src ./src
COPY public ./public
RUN mkdir -p /data /output && chown -R node:node /data /output
USER node
ENV NODE_ENV=production PORT=3000 DATA_DIR=/data OUTPUT_DIR=/output MAX_PROJECT_SPEND_USD=0
EXPOSE 3000
CMD ["npm", "start"]
