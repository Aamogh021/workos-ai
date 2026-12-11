# WorkOS AI web — production image.
# Build context must be the repository root (pnpm workspace lockfile):
#   docker build -f apps/web/Dockerfile .

FROM node:22-alpine AS build

WORKDIR /app

RUN corepack enable

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json ./apps/web/package.json
RUN pnpm install --filter @workos/web --frozen-lockfile

COPY apps/web ./apps/web
RUN pnpm --filter @workos/web build

FROM nginx:alpine

COPY apps/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/apps/web/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
