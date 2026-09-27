FROM node:22-alpine@sha256:0a7108bf6c7bf5de370ffb1a3ed6be93d405b43ff159f681a8d18c0e2bc2e402
WORKDIR /opt/wizard-social
COPY app/package.json app/package-lock.json ./
COPY app/ ./
ENV NODE_ENV=production
EXPOSE 8787
CMD ["node", "portal.mjs"]
