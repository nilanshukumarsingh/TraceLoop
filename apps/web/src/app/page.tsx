"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  Background,
  Controls,
  Handle,
  Position,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { X, RefreshCw, GitPullRequest, GitCommit, Package, CheckCircle2, Rocket, AlertTriangle } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface ChangeNodeData extends Record<string, unknown> {
  kind: "pr" | "commit" | "dependency" | "ci" | "deployment" | "error";
  label: string;
  subtitle: string;
  risk_score?: number;
  risk_tier?: string;
  status?: string;
  details: Record<string, unknown>;
}

function ChangeNode({ data }: NodeProps<Node<ChangeNodeData>>) {
  const kindColors: Record<string, string> = {
    pr: data.risk_tier === "HIGH" ? "#EF4444" : data.risk_tier === "MEDIUM" ? "#F59E0B" : "#06B6D4",
    commit: "#94A3B8",
    dependency: "#F59E0B",
    ci: data.status === "failed" ? "#EF4444" : "#10B981",
    deployment: "#06B6D4",
    error: "#EF4444",
  };
  const accent = kindColors[data.kind] || "#06B6D4";
  const IconMap = {
    pr: GitPullRequest,
    commit: GitCommit,
    dependency: Package,
    ci: CheckCircle2,
    deployment: Rocket,
    error: AlertTriangle,
  };
  const Icon = IconMap[data.kind] || GitPullRequest;

  return (
    <div
      className="min-w-[210px] max-w-[240px] bg-[var(--bg-surface)] border px-3 py-2 shadow-sm cursor-pointer hover:brightness-110 transition-all"
      style={{ borderColor: accent }}
    >
      <Handle type="target" position={Position.Left} className="!bg-[#06B6D4] !w-2 !h-2 !border-0" />
      <div className="flex items-center justify-between gap-2 mb-1">
        <div className="flex items-center gap-1.5 text-[10px] font-mono-code uppercase tracking-wider" style={{ color: accent }}>
          <Icon className="w-3 h-3" />
          <span>{data.kind}</span>
        </div>
        {typeof data.risk_score === "number" && (
          <span className="text-[10px] font-mono-code px-1 py-0.2 bg-[var(--bg-elevated)]" style={{ color: accent }}>
            p̂={data.risk_score.toFixed(2)}
          </span>
        )}
      </div>
      <div className="text-xs font-semibold font-mono-code truncate">{data.label}</div>
      <div className="text-[11px] text-[var(--text-secondary)] truncate mt-0.5">{data.subtitle}</div>
      <Handle type="source" position={Position.Right} className="!bg-[#06B6D4] !w-2 !h-2 !border-0" />
    </div>
  );
}

const nodeTypes = { changeNode: ChangeNode };

function ChangeGraphInner() {
  const [nodes, setNodes] = useState<Node<ChangeNodeData>[]>([]);
  const [edges, setEdges] = useState<Edge[]>([]);
  const [selected, setSelected] = useState<ChangeNodeData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const { fitView } = useReactFlow();

  const loadGraph = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch<{ nodes: Node<ChangeNodeData>[]; edges: Edge[] }>("/v1/graph");
      setNodes(data.nodes);
      setEdges(
        data.edges.map((e) => ({
          ...e,
          style: { stroke: "#06B6D4", strokeWidth: 1.5 },
        }))
      );
      setTimeout(() => fitView({ padding: 0.12, duration: 250 }), 50);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Change Graph from API");
    } finally {
      setLoading(false);
    }
  }, [fitView]);

  useEffect(() => {
    loadGraph();
  }, [loadGraph]);

  return (
    <div className="flex-1 flex flex-col h-[calc(100vh-3rem)]">
      {/* Compact Telemetry Subheader */}
      <div className="h-10 border-b border-[var(--border-hairline)] bg-[var(--bg-surface)] px-4 flex items-center justify-between text-xs">
        <div className="flex items-center gap-4">
          <span className="font-semibold">Change Graph Explorer</span>
          <span className="font-mono-code text-[11px] text-[var(--text-muted)]">
            PR → COMMIT → DEP DIFF / CI → DEPLOYMENT → RUNTIME ERROR
          </span>
        </div>
        <div className="flex items-center gap-3">
          <span className="font-mono-code text-[11px] text-[var(--text-secondary)]">
            {nodes.length} nodes · {edges.length} edges
          </span>
          <button
            onClick={loadGraph}
            className="flex items-center gap-1.5 px-2.5 py-1 border border-[var(--border-hairline)] hover:bg-[var(--bg-elevated)] text-xs font-mono-code"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
            <span>Sync Graph</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="px-4 py-2 bg-[#EF4444]/10 border-b border-[#EF4444]/40 text-[#EF4444] text-xs font-mono-code">
          API Connection Error: {error} — Ensure FastAPI is running on port 8000.
        </div>
      )}

      {/* Main Graph + Slide-over Evidence Inspector */}
      <div className="flex-1 relative flex">
        <div className="flex-1 h-full">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodeClick={(_, node) => setSelected(node.data)}
            fitView
            minZoom={0.2}
            maxZoom={1.8}
          >
            <Background color="#1E2230" gap={20} size={1} />
            <Controls />
          </ReactFlow>
        </div>

        {selected && (
          <aside className="w-[440px] border-l border-[var(--border-hairline)] bg-[var(--bg-surface)] flex flex-col h-full overflow-y-auto">
            <div className="px-4 py-3 border-b border-[var(--border-hairline)] flex items-center justify-between">
              <div>
                <div className="text-[10px] font-mono-code uppercase text-[#06B6D4]">
                  Evidence Inspector · {selected.kind}
                </div>
                <div className="text-sm font-semibold font-mono-code">{selected.label}</div>
              </div>
              <button
                onClick={() => setSelected(null)}
                className="p-1 border border-[var(--border-hairline)] hover:bg-[var(--bg-elevated)]"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>

            <div className="p-4 space-y-4 text-xs">
              <div className="elevated-panel p-3">
                <div className="text-[10px] font-mono-code uppercase text-[var(--text-muted)] mb-1">Summary</div>
                <div className="text-[var(--text-primary)]">{selected.subtitle}</div>
              </div>

              {selected.kind === "commit" && Array.isArray(selected.details.files) && (
                <div className="space-y-3">
                  <div className="text-[10px] font-mono-code uppercase text-[var(--text-muted)]">
                    Raw Unified Diffs
                  </div>
                  {(selected.details.files as { file_path: string; la: number; ld: number; patch: string }[]).map((f, i) => (
                    <div key={i} className="border border-[var(--border-hairline)] bg-[var(--bg-canvas)]">
                      <div className="px-2.5 py-1.5 border-b border-[var(--border-hairline)] flex justify-between font-mono-code text-[11px]">
                        <span>{f.file_path}</span>
                        <span>
                          <span className="text-[#10B981]">+{f.la}</span>{" "}
                          <span className="text-[#EF4444]">-{f.ld}</span>
                        </span>
                      </div>
                      <pre className="p-2.5 text-[11px] font-mono-code overflow-x-auto text-[var(--text-secondary)] whitespace-pre-wrap">
                        {f.patch || "// No unified patch text"}
                      </pre>
                    </div>
                  ))}
                </div>
              )}

              {selected.kind === "error" && (
                <div className="space-y-2">
                  <div className="text-[10px] font-mono-code uppercase text-[#EF4444]">Runtime Stack Trace</div>
                  <pre className="p-3 border border-[#EF4444]/40 bg-[var(--bg-canvas)] text-[11px] font-mono-code overflow-x-auto text-[#FCA5A5] whitespace-pre-wrap">
                    {String(selected.details.stack_trace || "")}
                  </pre>
                </div>
              )}

              <div>
                <div className="text-[10px] font-mono-code uppercase text-[var(--text-muted)] mb-1.5">
                  Structured Telemetry Payload
                </div>
                <pre className="p-3 border border-[var(--border-hairline)] bg-[var(--bg-canvas)] text-[11px] font-mono-code overflow-x-auto text-[var(--text-secondary)]">
                  {JSON.stringify(selected.details, null, 2)}
                </pre>
              </div>
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}

export default function ChangeGraphPage() {
  return (
    <ReactFlowProvider>
      <ChangeGraphInner />
    </ReactFlowProvider>
  );
}
