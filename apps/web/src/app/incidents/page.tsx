"use client";

import React, { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, HelpCircle, XCircle, Sparkles } from "lucide-react";
import { apiFetch, type CorrelationResponse, type ErrorEventItem } from "@/lib/api";

export default function IncidentsPage() {
  const [errors, setErrors] = useState<ErrorEventItem[]>([]);
  const [selectedError, setSelectedError] = useState<ErrorEventItem | null>(null);
  const [correlation, setCorrelation] = useState<CorrelationResponse | null>(null);
  const [loadingCorr, setLoadingCorr] = useState(false);
  const [feedbackStatus, setFeedbackStatus] = useState<string | null>(null);

  const loadErrors = async () => {
    const data = await apiFetch<ErrorEventItem[]>("/v1/errors");
    setErrors(data);
    if (data.length > 0 && !selectedError) {
      selectAndCorrelate(data[0]);
    }
  };

  const selectAndCorrelate = async (err: ErrorEventItem) => {
    setSelectedError(err);
    setFeedbackStatus(null);
    setLoadingCorr(true);
    try {
      const res = await apiFetch<CorrelationResponse>(`/v1/correlate/error/${err.id}?lookback_hours=72&top_k=5`, {
        method: "POST",
      });
      setCorrelation(res);
    } finally {
      setLoadingCorr(false);
    }
  };

  const sendFeedback = async (prId: number, verdict: "confirmed" | "rejected" | "inconclusive") => {
    if (!selectedError) return;
    await apiFetch(`/v1/errors/${selectedError.id}/feedback`, {
      method: "POST",
      body: JSON.stringify({ pr_id: prId, verdict, notes: `Verified in Incident Workbench for error #${selectedError.id}` }),
    });
    setFeedbackStatus(`Recorded provenance verdict: ${verdict.toUpperCase()} for PR #${prId}`);
    const refreshed = await apiFetch<ErrorEventItem[]>("/v1/errors");
    setErrors(refreshed);
  };

  useEffect(() => {
    loadErrors();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const matchedFilesSet = new Set(correlation?.candidates[0]?.matched_files || []);

  return (
    <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 h-[calc(100vh-3rem)]">
      {/* Left Pane: Live Error Stream & Stack Trace */}
      <div className="lg:col-span-5 border-r border-[var(--border-hairline)] flex flex-col overflow-hidden">
        <div className="h-10 border-b border-[var(--border-hairline)] bg-[var(--bg-surface)] px-4 flex items-center justify-between">
          <span className="text-xs font-semibold">Live Error Stream ({errors.length})</span>
          <span className="text-[11px] font-mono-code text-[#EF4444]">SPIKE DETECTOR ACTIVE</span>
        </div>

        <div className="h-1/2 overflow-y-auto divide-y divide-[var(--border-hairline)] border-b border-[var(--border-hairline)]">
          {errors.map((err) => {
            const active = selectedError?.id === err.id;
            return (
              <button
                key={err.id}
                onClick={() => selectAndCorrelate(err)}
                className={`w-full text-left px-4 py-3 transition-colors ${
                  active ? "bg-[#EF4444]/10" : "hover:bg-[var(--bg-surface)]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono-code text-xs text-[#EF4444] font-semibold truncate">{err.error_type}</span>
                  <div className="flex items-center gap-2 shrink-0">
                    {err.spike_detected && (
                      <span className="text-[10px] font-mono-code px-1.5 py-0.5 border border-[#EF4444]/50 text-[#EF4444]">
                        SPIKE
                      </span>
                    )}
                    <span className="text-[11px] font-mono-code text-[var(--text-muted)]">×{err.occurrence_count}</span>
                  </div>
                </div>
                <div className="text-xs text-[var(--text-secondary)] truncate mt-1">{err.message}</div>
                <div className="text-[10px] font-mono-code text-[var(--text-muted)] mt-1">
                  {err.normalized_signature} · {err.service}
                </div>
              </button>
            );
          })}
        </div>

        {/* Highlighted Stack Trace */}
        <div className="flex-1 bg-[var(--bg-canvas)] p-4 overflow-y-auto">
          <div className="text-[10px] font-mono-code uppercase text-[var(--text-muted)] mb-2">
            Stack Trace (Matched Change Graph Frames Highlighted)
          </div>
          {selectedError ? (
            <div className="space-y-1 font-mono-code text-[11px]">
              {selectedError.stack_trace.split("\n").map((line, i) => {
                const isMatch = Array.from(matchedFilesSet).some((f) => line.includes(f));
                return (
                  <div
                    key={i}
                    className={`px-2 py-0.5 ${
                      isMatch ? "bg-[#06B6D4]/15 border-l-2 border-[#06B6D4] text-[#06B6D4]" : "text-[var(--text-secondary)]"
                    }`}
                  >
                    {line}
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="text-xs text-[var(--text-muted)]">Select an error event.</div>
          )}
        </div>
      </div>

      {/* Right Pane: Ranked Candidate Causes & Grounded LLM Synthesis */}
      <div className="lg:col-span-7 bg-[var(--bg-surface)] overflow-y-auto p-5 space-y-5">
        {loadingCorr ? (
          <div className="text-xs font-mono-code text-[#06B6D4]">Computing deterministic S(c,e) & grounded synthesis...</div>
        ) : correlation ? (
          <>
            {/* Grounded LLM Narrative */}
            <div className="border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-xs font-semibold">
                  <Sparkles className="w-3.5 h-3.5 text-[#06B6D4]" />
                  <span>Grounded Root-Cause Synthesis</span>
                </div>
                <span
                  className={`text-[10px] font-mono-code px-1.5 py-0.5 border ${
                    correlation.llm_synthesis.uncertainty_flag
                      ? "border-[#F59E0B]/50 text-[#F59E0B]"
                      : "border-[#10B981]/50 text-[#10B981]"
                  }`}
                >
                  CONFIDENCE: {correlation.llm_synthesis.confidence}
                </span>
              </div>

              <p className="text-xs leading-relaxed text-[var(--text-primary)]">{correlation.llm_synthesis.summary}</p>

              {correlation.llm_synthesis.uncertainty_flag && correlation.llm_synthesis.uncertainty_reason && (
                <div className="flex items-center gap-2 text-[11px] text-[#F59E0B] font-mono-code">
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                  <span>{correlation.llm_synthesis.uncertainty_reason}</span>
                </div>
              )}

              {/* Clickable Evidence Chips */}
              <div className="flex flex-wrap gap-1.5 pt-1">
                {correlation.llm_synthesis.citations.map((cit, idx) => (
                  <span
                    key={idx}
                    title={cit.detail}
                    className="text-[11px] font-mono-code px-2 py-0.5 border border-[#06B6D4]/40 bg-[#06B6D4]/10 text-[#06B6D4]"
                  >
                    [{cit.kind}] {cit.identifier}
                  </span>
                ))}
              </div>
            </div>

            {feedbackStatus && (
              <div className="p-2.5 border border-[#10B981]/50 bg-[#10B981]/10 text-[#10B981] text-xs font-mono-code">
                {feedbackStatus}
              </div>
            )}

            {/* Ranked Candidate Causes */}
            <div className="space-y-3">
              <div className="text-[11px] font-mono-code uppercase text-[var(--text-muted)]">
                Deterministically Ranked Candidates · S(c,e) = 0.20·T + 0.40·F + 0.25·D + 0.15·M
              </div>

              {correlation.candidates.map((cand) => (
                <div key={cand.pr_id} className="border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-3.5 space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-mono-code px-1.5 py-0.5 bg-[#06B6D4]/15 text-[#06B6D4]">
                          RANK #{cand.rank}
                        </span>
                        <span className="text-xs font-mono-code font-semibold">PR #{cand.pr_number}</span>
                        <span className="text-xs text-[var(--text-primary)]">{cand.pr_title}</span>
                      </div>
                      <div className="text-[11px] font-mono-code text-[var(--text-muted)] mt-1">
                        Author: {cand.author} · Commits: {cand.matched_commits.map((s) => s.slice(0, 10)).join(", ")}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="text-sm font-mono-code font-bold text-[#06B6D4]">{cand.composite_score.toFixed(3)}</div>
                      <div className="text-[10px] font-mono-code text-[var(--text-muted)]">S(c,e)</div>
                    </div>
                  </div>

                  {/* T, F, D, M Breakdown Bar */}
                  <div className="grid grid-cols-4 gap-2 text-[11px] font-mono-code">
                    <div className="p-1.5 border border-[var(--border-hairline)]">
                      <span className="text-[var(--text-muted)]">T (Decay):</span>{" "}
                      <span className="text-[var(--text-primary)]">{cand.breakdown.T.toFixed(2)}</span>
                    </div>
                    <div className="p-1.5 border border-[var(--border-hairline)]">
                      <span className="text-[var(--text-muted)]">F (AST):</span>{" "}
                      <span className="text-[#06B6D4]">{cand.breakdown.F.toFixed(2)}</span>
                    </div>
                    <div className="p-1.5 border border-[var(--border-hairline)]">
                      <span className="text-[var(--text-muted)]">D (Deps):</span>{" "}
                      <span className="text-[#F59E0B]">{cand.breakdown.D.toFixed(2)}</span>
                    </div>
                    <div className="p-1.5 border border-[var(--border-hairline)]">
                      <span className="text-[var(--text-muted)]">M (Deploy):</span>{" "}
                      <span className="text-[#10B981]">{cand.breakdown.M.toFixed(2)}</span>
                    </div>
                  </div>

                  {/* Provenance Feedback Buttons */}
                  <div className="flex items-center gap-2 pt-1">
                    <button
                      onClick={() => sendFeedback(cand.pr_id, "confirmed")}
                      className="flex items-center gap-1 px-2.5 py-1 text-[11px] font-mono-code border border-[#10B981]/50 text-[#10B981] hover:bg-[#10B981]/10"
                    >
                      <CheckCircle2 className="w-3 h-3" />
                      <span>Confirm Cause</span>
                    </button>
                    <button
                      onClick={() => sendFeedback(cand.pr_id, "rejected")}
                      className="flex items-center gap-1 px-2.5 py-1 text-[11px] font-mono-code border border-[#EF4444]/50 text-[#EF4444] hover:bg-[#EF4444]/10"
                    >
                      <XCircle className="w-3 h-3" />
                      <span>Reject</span>
                    </button>
                    <button
                      onClick={() => sendFeedback(cand.pr_id, "inconclusive")}
                      className="flex items-center gap-1 px-2.5 py-1 text-[11px] font-mono-code border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)]"
                    >
                      <HelpCircle className="w-3 h-3" />
                      <span>Mark Inconclusive</span>
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </>
        ) : (
          <div className="text-xs text-[var(--text-muted)]">Select an incident to run correlation.</div>
        )}
      </div>
    </div>
  );
}
