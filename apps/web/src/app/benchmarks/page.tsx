"use client";

import React, { useState } from "react";
import { Play, Zap } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface EvalResponse {
  summary: {
    variant: string;
    precision_at_1: number;
    precision_at_3: number;
    mrr: number;
    scenarios_evaluated: number;
  };
  ablation_table: {
    variant: string;
    precision_at_1: number;
    precision_at_3: number;
    mrr: number;
    scenarios_evaluated: number;
  }[];
  scenarios: {
    scenario_id: string;
    title: string;
    category: string;
    ground_truth_pr_number: number;
    predicted_rank: number | null;
    top_predicted_pr_number: number | null;
    top_score: number;
    hit_at_1: boolean;
  }[];
}

export default function BenchmarksPage() {
  const [result, setResult] = useState<EvalResponse | null>(null);
  const [running, setRunning] = useState(false);

  const runEvaluation = async () => {
    setRunning(true);
    try {
      const data = await apiFetch<EvalResponse>("/v1/eval/run?live_http=true", { method: "POST" });
      setResult(data);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="flex-1 p-5 space-y-5 max-w-[1440px] w-full mx-auto">
      <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-3">
        <div>
          <h1 className="text-sm font-semibold">Live Fault-Injection & Feature Ablation Lab</h1>
          <p className="text-xs text-[var(--text-secondary)] font-mono-code mt-0.5">
            Executes 15 scripted code & non-semver dependency breaks against target-demo-service
          </p>
        </div>
        <button
          onClick={runEvaluation}
          disabled={running}
          className="flex items-center gap-2 px-3.5 py-2 border border-[#06B6D4] bg-[#06B6D4]/15 text-[#06B6D4] hover:bg-[#06B6D4]/25 text-xs font-mono-code"
        >
          {running ? <Zap className="w-3.5 h-3.5 animate-pulse" /> : <Play className="w-3.5 h-3.5" />}
          <span>{running ? "Injecting 15 Faults..." : "Run 15-Scenario Benchmark"}</span>
        </button>
      </div>

      {result ? (
        <>
          {/* KPI Strip */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="surface-panel p-3.5">
              <div className="text-[10px] font-mono-code uppercase text-[var(--text-muted)]">Precision@1</div>
              <div className="text-xl font-mono-code font-bold text-[#10B981] mt-1">
                {(result.summary.precision_at_1 * 100).toFixed(1)}%
              </div>
            </div>
            <div className="surface-panel p-3.5">
              <div className="text-[10px] font-mono-code uppercase text-[var(--text-muted)]">Precision@3</div>
              <div className="text-xl font-mono-code font-bold text-[#06B6D4] mt-1">
                {(result.summary.precision_at_3 * 100).toFixed(1)}%
              </div>
            </div>
            <div className="surface-panel p-3.5">
              <div className="text-[10px] font-mono-code uppercase text-[var(--text-muted)]">Mean Reciprocal Rank</div>
              <div className="text-xl font-mono-code font-bold text-[#06B6D4] mt-1">{result.summary.mrr.toFixed(4)}</div>
            </div>
            <div className="surface-panel p-3.5">
              <div className="text-[10px] font-mono-code uppercase text-[var(--text-muted)]">Scenarios Evaluated</div>
              <div className="text-xl font-mono-code font-bold mt-1">{result.summary.scenarios_evaluated}</div>
            </div>
          </div>

          {/* Ablation Table */}
          <div className="surface-panel overflow-x-auto">
            <div className="px-4 py-2.5 border-b border-[var(--border-hairline)] text-xs font-semibold">
              Feature Ablation & Baseline Comparison
            </div>
            <table className="w-full text-left border-collapse text-xs font-mono-code">
              <thead className="border-b border-[var(--border-hairline)] text-[11px] uppercase text-[var(--text-muted)]">
                <tr>
                  <th className="px-4 py-2">Model / Ablation Variant</th>
                  <th className="px-4 py-2">Precision@1</th>
                  <th className="px-4 py-2">Precision@3</th>
                  <th className="px-4 py-2">MRR</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-hairline)]">
                {result.ablation_table.map((row, idx) => (
                  <tr key={row.variant} className={idx === 0 ? "bg-[#06B6D4]/5" : ""}>
                    <td className="px-4 py-2.5 font-sans font-medium">{row.variant}</td>
                    <td className="px-4 py-2.5 text-[#10B981]">{(row.precision_at_1 * 100).toFixed(1)}%</td>
                    <td className="px-4 py-2.5 text-[#06B6D4]">{(row.precision_at_3 * 100).toFixed(1)}%</td>
                    <td className="px-4 py-2.5">{row.mrr.toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Per-Scenario Ground Truth Results */}
          <div className="surface-panel overflow-x-auto">
            <div className="px-4 py-2.5 border-b border-[var(--border-hairline)] text-xs font-semibold">
              Per-Scenario Correlation Trace
            </div>
            <table className="w-full text-left border-collapse text-xs">
              <thead className="border-b border-[var(--border-hairline)] text-[11px] font-mono-code uppercase text-[var(--text-muted)]">
                <tr>
                  <th className="px-4 py-2">ID</th>
                  <th className="px-4 py-2">Scenario</th>
                  <th className="px-4 py-2">Category</th>
                  <th className="px-4 py-2">Ground Truth</th>
                  <th className="px-4 py-2">Top Predicted</th>
                  <th className="px-4 py-2">Rank</th>
                  <th className="px-4 py-2">Score S(c,e)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-hairline)] font-mono-code">
                {result.scenarios.map((s) => (
                  <tr key={s.scenario_id} className="hover:bg-[var(--bg-elevated)]">
                    <td className="px-4 py-2 text-[#06B6D4]">{s.scenario_id}</td>
                    <td className="px-4 py-2 font-sans">{s.title}</td>
                    <td className="px-4 py-2 text-[var(--text-muted)]">{s.category}</td>
                    <td className="px-4 py-2">PR #{s.ground_truth_pr_number}</td>
                    <td className="px-4 py-2">PR #{s.top_predicted_pr_number ?? "-"}</td>
                    <td className="px-4 py-2">
                      <span className={s.hit_at_1 ? "text-[#10B981]" : "text-[#F59E0B]"}>#{s.predicted_rank ?? "N/A"}</span>
                    </td>
                    <td className="px-4 py-2">{s.top_score.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <div className="surface-panel p-8 text-center text-xs text-[var(--text-secondary)] font-mono-code">
          Click &quot;Run 15-Scenario Benchmark&quot; to trigger synthetic regressions and evaluate Precision@1, Precision@3, and MRR.
        </div>
      )}
    </div>
  );
}
