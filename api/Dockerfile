FROM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202

WORKDIR /app

# Installe les dépendances séparément pour profiter du cache Docker
COPY api/package*.json ./
RUN npm ci --omit=dev

COPY api ./

EXPOSE 8100

USER node

CMD ["node", "serveur.js"]
