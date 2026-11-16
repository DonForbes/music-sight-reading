# syntax=docker/dockerfile:1

# — builder stage: compile the static site —
FROM node:24-alpine AS builder
WORKDIR /app

COPY package.json pnpm-lock.yaml ./
RUN corepack enable && corepack prepare
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile

COPY . .
RUN pnpm build

# — runtime stage: nginx serves the files and proxies /api to the backend —
FROM nginxinc/nginx-unprivileged:1.29-alpine
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=builder /app/dist /usr/share/nginx/html

# host:port of the backend service; nginx's entrypoint substitutes it into the template.
ENV API_UPSTREAM=backend:8000
# Have the entrypoint set NGINX_LOCAL_RESOLVERS from /etc/resolv.conf for the template's resolver.
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=10s --retries=3 CMD wget -qO- http://127.0.0.1:8080/healthz || exit 1
