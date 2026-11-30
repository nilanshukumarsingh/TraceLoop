FROM node:24-alpine

WORKDIR /app
COPY data/manifests/scenarios.json /app/data/manifests/scenarios.json
COPY packages/target-demo-service /app/packages/target-demo-service

WORKDIR /app/packages/target-demo-service
EXPOSE 8080

CMD ["node", "server.mjs"]
