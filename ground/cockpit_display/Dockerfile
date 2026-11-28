# syntax=docker/dockerfile:1

# The cockpit display, served by nginx. Works on arm64 and amd64.

# Build stage: npm installs the exact package versions from package-lock.json, then Vite
# builds the page into dist/.
FROM node:24-slim AS build
WORKDIR /app
# Packages first, so a code change does not reinstall them.
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# Runtime stage: nginx serves only the built files. This nginx image runs as a non-root
# user and listens on port 8080.
FROM nginxinc/nginx-unprivileged:1.30-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
