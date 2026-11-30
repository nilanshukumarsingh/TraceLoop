FROM node:24-alpine AS builder
WORKDIR /app
COPY apps/web/package.json /app/apps/web/package.json
WORKDIR /app/apps/web
RUN npm install
COPY apps/web /app/apps/web
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
RUN npm run build

FROM node:24-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production
COPY --from=builder /app/apps/web/.next/standalone ./
COPY --from=builder /app/apps/web/.next/static ./.next/static
COPY --from=builder /app/apps/web/public ./public 2>/dev/null || true
EXPOSE 3000
CMD ["node", "server.js"]
