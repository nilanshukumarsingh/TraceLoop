export interface TraceLoopConfig {
  endpoint: string;
  service: string;
  environment?: string;
  releaseId?: string;
}

export class TraceLoopClient {
  private readonly endpoint: string;
  private readonly service: string;
  private readonly environment: string;
  private readonly releaseId?: string;

  constructor(config: TraceLoopConfig) {
    this.endpoint = config.endpoint.replace(/\/+$/, "");
    this.service = config.service;
    this.environment = config.environment ?? "production";
    this.releaseId = config.releaseId;
  }

  async captureException(err: Error, metadata: Record<string, unknown> = {}): Promise<unknown> {
    const payload = {
      service: this.service,
      environment: this.environment,
      release_id: this.releaseId,
      error_type: err.name || "Error",
      message: err.message || String(err),
      stack_trace: err.stack || `${err.name}: ${err.message}`,
      timestamp: new Date().toISOString(),
      metadata,
    };

    const res = await fetch(`${this.endpoint}/v1/errors`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      throw new Error(`TraceLoop ingestion failed: ${res.status}`);
    }
    return res.json();
  }
}

export function initTraceLoop(config: TraceLoopConfig): TraceLoopClient {
  return new TraceLoopClient(config);
}
