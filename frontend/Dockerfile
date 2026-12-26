FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY tsconfig.json vite.config.ts index.html ./
COPY src ./src
RUN npm run build

# HTTPS deployment, see documentation/DEPLOYMENT.md
FROM caddy:2-alpine AS https
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv

# Plain HTTP for use on one computer
FROM build AS http
EXPOSE 5173
CMD ["npm", "run", "preview"]
