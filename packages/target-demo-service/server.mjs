import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 8080);
const TRACELOOP_API_URL = (process.env.TRACELOOP_API_URL || "http://localhost:8000").replace(/\/+$/, "");

const scenariosPath = path.resolve(__dirname, "../../data/manifests/scenarios.json");
const scenarios = JSON.parse(fs.readFileSync(scenariosPath, "utf-8"));
const scenarioMap = new Map(scenarios.map((s) => [s.scenario_id, s]));

function buildSyntheticStack(scen) {
  return [
    scen.error_signature,
    `    at ${scen.stack_frame_symbol} (/app/${scen.stack_frame_file}:24:11)`,
    `    at Router.dispatch (/app/src/server.ts:88:5)`,
    `    at Server.<anonymous> (/app/src/index.ts:14:3)`,
  ].join("\n");
}

async function shipErrorToTraceLoop(scen, stackTrace) {
  const errType = scen.error_signature.split(":")[0] || "Error";
  try {
    const res = await fetch(`${TRACELOOP_API_URL}/v1/errors`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        service: scen.service,
        environment: "production",
        release_id: "rel-2026.11.30-rc1",
        error_type: errType,
        message: scen.error_signature,
        stack_trace: stackTrace,
        metadata: { scenario_id: scen.scenario_id, category: scen.category },
      }),
    });
    return await res.json();
  } catch (err) {
    return { ingested: false, error: String(err) };
  }
}

const server = http.createServer(async (req, res) => {
  res.setHeader("Content-Type", "application/json");
  res.setHeader("Access-Control-Allow-Origin", "*");

  if (req.url === "/healthz" && req.method === "GET") {
    res.writeHead(200);
    res.end(JSON.stringify({ status: "ok", service: "target-demo-service", scenarios: scenarios.length }));
    return;
  }

  if (req.url === "/api/scenarios" && req.method === "GET") {
    res.writeHead(200);
    res.end(JSON.stringify(scenarios));
    return;
  }

  const match = req.url?.match(/^\/api\/scenarios\/trigger\/(SCEN-\d+)$/);
  if (match && req.method === "POST") {
    const scen = scenarioMap.get(match[1]);
    if (!scen) {
      res.writeHead(404);
      res.end(JSON.stringify({ error: "Unknown scenario" }));
      return;
    }
    const stackTrace = buildSyntheticStack(scen);
    const ingestion = await shipErrorToTraceLoop(scen, stackTrace);
    res.writeHead(200);
    res.end(
      JSON.stringify({
        scenario_id: scen.scenario_id,
        title: scen.title,
        message: scen.error_signature,
        stack_trace: stackTrace,
        traceloop_ingestion: ingestion,
      })
    );
    return;
  }

  res.writeHead(404);
  res.end(JSON.stringify({ error: "Not found" }));
});

server.listen(PORT, "0.0.0.0", () => {
  console.log(`[target-demo-service] Listening on :${PORT}, shipping errors to ${TRACELOOP_API_URL}`);
});
