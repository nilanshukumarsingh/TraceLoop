"use client";

import React, { useEffect, useState } from "react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  LineChart,
  Line,
  CartesianGrid,
  ReferenceLine,
} from "recharts";
import { RotateCcw, ArrowUpRight, ShieldAlert } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface ModelEntry {
  model_id: string;
  name: string;
  algorithm: string;
  stage: string;
  dataset_sha256: string;
  artifact_sha256: string;
  test_metrics: {
    roc_auc: number;
    pr_auc: number;
    f1: number;
    brier_score: number;
    calibration_curve?: { mean_predicted: number; fraction_positive: number }[];
  };
}

interface DriftReport {
  overall_status: string;
  max_psi: number;
  alert_count: number;
  warning_count: number;
  policy: string;
  features: { feature: string; psi: number; status: string }[];
}

export default function MLOpsPage() {
  const [registry, setRegistry] = useState<{ models: ModelEntry[]; active_model_id: string | null; shadow_model_id: string | null }>({
    models: [],
    active_model_id: null,
    shadow_model_id: null,
  });
  const [drift, setDrift] = useState<DriftReport | null>(null);

  const loadAll = async () => {
    const [reg, dr] = await Promise.all([
      apiFetch<typeof registry>("/v1/mlops/registry"),
      apiFetch<DriftReport>("/v1/mlops/drift"),
    ]);
    setRegistry(reg);
    setDrift(dr);
  };

  useEffect(() => {
    loadAll();
  }, []);

  const promote = async (modelId: string, targetStage: "production" | "shadow") => {
    await apiFetch("/v1/mlops/promote", {
      method: "POST",
      body: JSON.stringify({ model_id: modelId, target_stage: targetStage }),
    });
    await loadAll();
  };

  const rollback = async () => {
    await apiFetch("/v1/mlops/rollback", { method: "POST" });
    await loadAll();
  };

  const activeModel = registry.models.find((m) => m.model_id === registry.active_model_id) || registry.models[0];
  const calData = activeModel?.test_metrics?.calibration_curve || [];

  return (
    <div className="flex-1 p-5 space-y-5 max-w-[1440px] w-full mx-auto">
      <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-3">
        <div>
          <h1 className="text-sm font-semibold">MLOps Control Plane & PSI Drift Monitor</h1>
          <p className="text-xs text-[var(--text-secondary)] font-mono-code mt-0.5">
            Active: {registry.active_model_id || "none"} · Shadow: {registry.shadow_model_id || "none"}
          </p>
        </div>
        <button
          onClick={rollback}
          className="flex items-center gap-1.5 px-3 py-1.5 border border-[#F59E0B]/50 text-[#F59E0B] hover:bg-[#F59E0B]/10 text-xs font-mono-code"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          <span>One-Click Rollback</span>
        </button>
      </div>

      {/* Model Registry Table */}
      <div className="surface-panel overflow-x-auto">
        <div className="px-4 py-2.5 border-b border-[var(--border-hairline)] text-xs font-semibold">
          MLflow Model Registry (Temporal Split Evaluation)
        </div>
        <table className="w-full text-left border-collapse text-xs">
          <thead className="border-b border-[var(--border-hairline)] text-[11px] font-mono-code uppercase text-[var(--text-muted)]">
            <tr>
              <th className="px-4 py-2">Model ID</th>
              <th className="px-4 py-2">Stage</th>
              <th className="px-4 py-2">ROC-AUC</th>
              <th className="px-4 py-2">PR-AUC</th>
              <th className="px-4 py-2">F1</th>
              <th className="px-4 py-2">Brier</th>
              <th className="px-4 py-2">Artifact SHA-256</th>
              <th className="px-4 py-2 text-right">Governance</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-hairline)] font-mono-code">
            {registry.models.map((m) => (
              <tr key={m.model_id} className="hover:bg-[var(--bg-elevated)]">
                <td className="px-4 py-2.5">
                  <div className="font-semibold text-[var(--text-primary)]">{m.model_id}</div>
                  <div className="text-[10px] text-[var(--text-muted)] font-sans">{m.name}</div>
                </td>
                <td className="px-4 py-2.5">
                  <span
                    className={`text-[10px] px-1.5 py-0.5 border uppercase ${
                      m.stage === "production"
                        ? "border-[#10B981]/50 text-[#10B981] bg-[#10B981]/10"
                        : m.stage === "shadow"
                        ? "border-[#06B6D4]/50 text-[#06B6D4] bg-[#06B6D4]/10"
                        : "border-[var(--border-hairline)] text-[var(--text-muted)]"
                    }`}
                  >
                    {m.stage}
                  </span>
                </td>
                <td className="px-4 py-2.5">{m.test_metrics.roc_auc.toFixed(4)}</td>
                <td className="px-4 py-2.5 text-[#06B6D4]">{m.test_metrics.pr_auc.toFixed(4)}</td>
                <td className="px-4 py-2.5">{m.test_metrics.f1.toFixed(4)}</td>
                <td className="px-4 py-2.5">{m.test_metrics.brier_score.toFixed(4)}</td>
                <td className="px-4 py-2.5 text-[var(--text-muted)]">{m.artifact_sha256.slice(0, 12)}…</td>
                <td className="px-4 py-2.5 text-right space-x-2">
                  {m.stage !== "production" && (
                    <button
                      onClick={() => promote(m.model_id, "production")}
                      className="inline-flex items-center gap-1 px-2 py-1 border border-[#10B981]/50 text-[#10B981] hover:bg-[#10B981]/10 text-[11px]"
                    >
                      <ArrowUpRight className="w-3 h-3" />
                      <span>Promote</span>
                    </button>
                  )}
                  {m.stage !== "shadow" && m.stage !== "production" && (
                    <button
                      onClick={() => promote(m.model_id, "shadow")}
                      className="inline-flex items-center gap-1 px-2 py-1 border border-[#06B6D4]/50 text-[#06B6D4] hover:bg-[#06B6D4]/10 text-[11px]"
                    >
                      <span>Shadow</span>
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Charts: PSI Drift & Probability Calibration */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="surface-panel p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <div className="text-xs font-semibold">Population Stability Index (PSI) Feature Drift</div>
              <div className="text-[11px] text-[var(--text-muted)] font-mono-code">
                Status: {drift?.overall_status.toUpperCase()} · Max PSI: {drift?.max_psi}
              </div>
            </div>
            <span className="flex items-center gap-1 text-[10px] font-mono-code text-[#F59E0B] border border-[#F59E0B]/40 px-2 py-0.5">
              <ShieldAlert className="w-3 h-3" />
              <span>AUTO-RETRAIN DISABLED</span>
            </span>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={(drift?.features || []).slice(0, 10)}>
                <CartesianGrid stroke="#1E2230" strokeDasharray="3 3" />
                <XAxis dataKey="feature" tick={{ fill: "#94A3B8", fontSize: 10 }} angle={-25} textAnchor="end" height={55} />
                <YAxis tick={{ fill: "#94A3B8", fontSize: 10 }} />
                <Tooltip contentStyle={{ backgroundColor: "#11131A", border: "1px solid #1E2230", fontSize: 11 }} />
                <ReferenceLine y={0.25} stroke="#EF4444" strokeDasharray="3 3" />
                <ReferenceLine y={0.1} stroke="#F59E0B" strokeDasharray="3 3" />
                <Bar dataKey="psi" fill="#06B6D4" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="surface-panel p-4 space-y-3">
          <div>
            <div className="text-xs font-semibold">Probability Calibration Curve ({activeModel?.model_id})</div>
            <div className="text-[11px] text-[var(--text-muted)] font-mono-code">
              Mean Predicted Probability vs. Observed Empirical Positive Fraction
            </div>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={calData}>
                <CartesianGrid stroke="#1E2230" strokeDasharray="3 3" />
                <XAxis dataKey="mean_predicted" tick={{ fill: "#94A3B8", fontSize: 10 }} />
                <YAxis domain={[0, 1]} tick={{ fill: "#94A3B8", fontSize: 10 }} />
                <Tooltip contentStyle={{ backgroundColor: "#11131A", border: "1px solid #1E2230", fontSize: 11 }} />
                <Line type="monotone" dataKey="fraction_positive" stroke="#10B981" strokeWidth={2} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
}
