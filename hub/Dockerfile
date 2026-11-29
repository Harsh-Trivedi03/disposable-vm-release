# syntax=docker/dockerfile:1
# IDP Portal (Backstage) - built from source in three stages.

# 1) Install everything and build the backend bundle (includes the frontend).
FROM node:24-bookworm AS build
WORKDIR /app
ENV CI=1 NODE_OPTIONS=--max-old-space-size=3072
COPY .yarn ./.yarn
COPY .yarnrc.yml package.json yarn.lock backstage.json tsconfig.json ./
COPY packages/app/package.json packages/app/
COPY packages/backend/package.json packages/backend/
RUN --mount=type=cache,target=/root/.yarn/berry/cache,sharing=locked \
    yarn install --immutable
COPY packages ./packages
COPY plugins ./plugins
# app.packages: all in the config drives frontend plugin discovery at build time
COPY app-config.yaml app-config.production.yaml ./
RUN yarn tsc && yarn build:backend

# 2) Production-only dependencies (native modules compiled here, with the toolchain).
FROM node:24-bookworm AS deps
WORKDIR /app
ENV NODE_ENV=production
COPY .yarn ./.yarn
COPY .yarnrc.yml backstage.json ./
COPY --from=build /app/yarn.lock /app/package.json /app/packages/backend/dist/skeleton.tar.gz ./
RUN tar xzf skeleton.tar.gz && rm skeleton.tar.gz
RUN --mount=type=cache,target=/root/.yarn/berry/cache,sharing=locked \
    yarn workspaces focus --all --production && rm -rf "$(yarn cache clean)"

# 3) Small runtime image: Node + mkdocs (for TechDocs) + the bundle.
FROM node:24-bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates tini \
 && python3 -m venv /opt/mkdocs \
 && /opt/mkdocs/bin/pip install --no-cache-dir 'mkdocs-techdocs-core>=1.4,<2' \
 && apt-get clean && rm -rf /var/lib/apt/lists/*
ENV PATH=/opt/mkdocs/bin:$PATH NODE_ENV=production
RUN mkdir /app && chown node:node /app
WORKDIR /app
COPY --from=deps --chown=node:node /app ./
COPY --from=build --chown=node:node /app/packages/backend/dist/bundle.tar.gz ./
USER node
RUN tar xzf bundle.tar.gz && rm bundle.tar.gz
COPY --chown=node:node app-config.yaml app-config.production.yaml ./
COPY --chown=node:node catalog ./catalog
EXPOSE 7007
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=5 \
  CMD node -e "fetch('http://127.0.0.1:7007/.backstage/health/v1/readiness').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["node", "packages/backend", "--config", "app-config.yaml", "--config", "app-config.production.yaml"]
