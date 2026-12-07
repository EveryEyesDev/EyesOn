# The Next.js frontend image (ADR-0016): CI builds it on every pull request
# and publishes it to GitHub (ghcr.io) only after a merge to main with every
# check passed. The VPS pulls it from there, like the backend one
# (deploy/update.sh).
#
# Two stages: the first installs the dependencies and builds; the second
# copies only the Next.js "standalone" server, the static files and public/.
# The final image holds neither the source code nor the development tools.

FROM node:24-alpine AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
# Dependencies first: if the code changes but the dependencies do not, Docker
# reuses this layer and the build is faster. npm ci: exactly the versions in
# package-lock.json that CI tested.
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# The backend address goes into the build: Next.js writes the rules that
# route /api/... to the backend (rewrites in next.config.ts) at compile time.
# Not a secret: it is the public API domain.
ARG BACKEND_URL=https://api.example.com
ENV BACKEND_URL=$BACKEND_URL NEXT_OUTPUT=standalone
RUN npm run build

FROM node:24-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
# An unprivileged user: if someone managed to run code in the container, it
# would not be root.
RUN adduser -S -u 10001 -H eyeson
COPY --from=build --chown=eyeson /app/.next/standalone ./
COPY --from=build --chown=eyeson /app/.next/static ./.next/static
COPY --from=build --chown=eyeson /app/public ./public
USER eyeson
EXPOSE 3000
CMD ["node", "server.js"]
