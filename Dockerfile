FROM node:22-alpine
WORKDIR /opt/wizard-social
COPY app/package.json app/package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts
COPY app/ ./
ENV NODE_ENV=production
EXPOSE 8787
CMD ["node", "portal.mjs"]
