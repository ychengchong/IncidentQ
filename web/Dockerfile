FROM node:24-bookworm-slim AS build
WORKDIR /app/web
COPY web/package*.json ./
RUN npm ci
COPY web/src src
COPY web/index.html web/tsconfig*.json web/vite.config.ts ./
COPY demo ../demo
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.28-alpine
COPY web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/web/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=10s CMD wget -qO- http://127.0.0.1:8080/readyz || exit 1
