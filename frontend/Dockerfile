# Build the SPA, then serve the static output from nginx. The Node toolchain
# stays in the build stage, so the shipped image is a web server and a folder
# of files — no npm, no source, nothing to exploit at runtime.

FROM node:22-alpine AS build

WORKDIR /app

# Copy the manifests first: this layer is cached until dependencies actually
# change, so editing a component does not reinstall node_modules.
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci 2>/dev/null || npm install

COPY frontend/ ./

# The build reads the repository-root .env through `envDir: '..'`, so the
# build context is the repository root and the file is mounted at ../.env.
COPY .env* ../

RUN npm run build


FROM nginx:1.27-alpine AS runtime

COPY --from=build /app/dist /usr/share/nginx/html
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

# Fail the container, not just the request, when nginx cannot answer.
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD wget -qO- http://localhost/ >/dev/null || exit 1
