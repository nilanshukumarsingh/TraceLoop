"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  type SortingState,
  useReactTable,
} from "@tanstack/react-table";
import { ArrowUpDown, Play } from "lucide-react";
import { apiFetch, type PullRequestItem } from "@/lib/api";

const columnHelper = createColumnHelper<PullRequestItem>();

export default function PullRequestsPage() {
  const [prs, setPrs] = useState<PullRequestItem[]>([]);
  const [selectedPr, setSelectedPr] = useState<PullRequestItem | null>(null);
  const [sorting, setSorting] = useState<SortingState>([{ id: "risk_score", desc: true }]);
  const [rescoring, setRescoring] = useState<number | null>(null);

  const loadPrs = async () => {
    const data = await apiFetch<PullRequestItem[]>("/v1/pull-requests");
    setPrs(data);
    if (data.length > 0 && !selectedPr) {
      setSelectedPr(data[0]);
    }
  };

  useEffect(() => {
    loadPrs();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleRescore = async (prId: number) => {
    setRescoring(prId);
    try {
      await apiFetch(`/v1/analyze/pr/${prId}`, { method: "POST" });
      const updated = await apiFetch<PullRequestItem[]>("/v1/pull-requests");
      setPrs(updated);
      const match = updated.find((p) => p.id === prId);
      if (match) setSelectedPr(match);
    } finally {
      setRescoring(null);
    }
  };

  const columns = useMemo(
    () => [
      columnHelper.accessor("pr_number", {
        header: "PR",
        cell: (info) => <span className="font-mono-code text-xs text-[#06B6D4]">#{info.getValue()}</span>,
      }),
      columnHelper.accessor("title", {
        header: "Title / Branch",
        cell: (info) => (
          <div>
            <div className="text-xs font-medium truncate max-w-[320px]">{info.getValue()}</div>
            <div className="text-[11px] font-mono-code text-[var(--text-muted)]">
              {info.row.original.author} · {info.row.original.branch}
            </div>
          </div>
        ),
      }),
      columnHelper.accessor("risk_score", {
        header: "Risk p̂",
        cell: (info) => {
          const val = info.getValue() ?? 0;
          const tier = info.row.original.risk_tier;
          const color = tier === "HIGH" ? "#EF4444" : tier === "MEDIUM" ? "#F59E0B" : "#10B981";
          return (
            <div className="flex items-center gap-2">
              <div className="w-16 h-1.5 bg-[var(--bg-elevated)] overflow-hidden">
                <div className="h-full" style={{ width: `${Math.round(val * 100)}%`, backgroundColor: color }} />
              </div>
              <span className="font-mono-code text-xs" style={{ color }}>
                {val.toFixed(2)}
              </span>
            </div>
          );
        },
      }),
      columnHelper.accessor("risk_tier", {
        header: "Tier",
        cell: (info) => {
          const tier = info.getValue() || "LOW";
          const cls =
            tier === "HIGH"
              ? "border-[#EF4444]/50 text-[#EF4444] bg-[#EF4444]/10"
              : tier === "MEDIUM"
              ? "border-[#F59E0B]/50 text-[#F59E0B] bg-[#F59E0B]/10"
              : "border-[#10B981]/50 text-[#10B981] bg-[#10B981]/10";
          return <span className={`text-[10px] font-mono-code px-1.5 py-0.5 border ${cls}`}>{tier}</span>;
        },
      }),
      columnHelper.accessor("ci_status", {
        header: "CI",
        cell: (info) => (
          <span
            className={`text-[11px] font-mono-code uppercase ${
              info.getValue() === "failed" ? "text-[#EF4444]" : "text-[#10B981]"
            }`}
          >
            {info.getValue()}
          </span>
        ),
      }),
    ],
    []
  );

  const table = useReactTable({
    data: prs,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  return (
    <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 h-[calc(100vh-3rem)]">
      {/* Left: High-Density Sortable PR Risk Table */}
      <div className="lg:col-span-7 border-r border-[var(--border-hairline)] overflow-y-auto">
        <div className="h-10 border-b border-[var(--border-hairline)] bg-[var(--bg-surface)] px-4 flex items-center justify-between">
          <span className="text-xs font-semibold">Proactive PR Risk Queue ({prs.length})</span>
          <span className="text-[11px] font-mono-code text-[var(--text-muted)]">
            FEATURES FROZEN AT pr_opened_at
          </span>
        </div>
        <table className="w-full text-left border-collapse">
          <thead className="bg-[var(--bg-surface)] border-b border-[var(--border-hairline)] text-[11px] font-mono-code uppercase text-[var(--text-muted)]">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>
                {hg.headers.map((header) => (
                  <th
                    key={header.id}
                    onClick={header.column.getToggleSortingHandler()}
                    className="px-3 py-2 cursor-pointer select-none hover:text-[var(--text-primary)]"
                  >
                    <div className="flex items-center gap-1">
                      {flexRender(header.column.columnDef.header, header.getContext())}
                      <ArrowUpDown className="w-3 h-3 opacity-50" />
                    </div>
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody className="divide-y divide-[var(--border-hairline)]">
            {table.getRowModel().rows.map((row) => {
              const isSelected = selectedPr?.id === row.original.id;
              return (
                <tr
                  key={row.id}
                  onClick={() => setSelectedPr(row.original)}
                  className={`cursor-pointer transition-colors ${
                    isSelected ? "bg-[#06B6D4]/10" : "hover:bg-[var(--bg-surface)]"
                  }`}
                >
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="px-3 py-2.5">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Right: Waterfall Feature Contributions & GitHub PR Bot Preview */}
      <div className="lg:col-span-5 bg-[var(--bg-surface)] overflow-y-auto p-4 space-y-5">
        {selectedPr ? (
          <>
            <div className="flex items-start justify-between gap-2 pb-3 border-b border-[var(--border-hairline)]">
              <div>
                <div className="text-[11px] font-mono-code text-[#06B6D4]">
                  PR #{selectedPr.pr_number} · {selectedPr.model_version}
                </div>
                <h2 className="text-sm font-semibold mt-0.5">{selectedPr.title}</h2>
              </div>
              <button
                onClick={() => handleRescore(selectedPr.id)}
                disabled={rescoring === selectedPr.id}
                className="flex items-center gap-1.5 px-2.5 py-1.5 border border-[#06B6D4]/50 text-[#06B6D4] hover:bg-[#06B6D4]/10 text-xs font-mono-code"
              >
                <Play className="w-3 h-3" />
                <span>{rescoring === selectedPr.id ? "Scoring..." : "Re-score"}</span>
              </button>
            </div>

            {/* Waterfall Feature Contribution Bars */}
            <div>
              <div className="text-[11px] font-mono-code uppercase text-[var(--text-muted)] mb-2">
                Feature Attribution Waterfall (Top Predictors)
              </div>
              <div className="space-y-2">
                {(selectedPr.feature_contributions || []).slice(0, 8).map((c) => {
                  const pos = c.contribution >= 0;
                  const widthPct = Math.min(100, Math.max(4, Math.abs(c.contribution) * 85));
                  return (
                    <div key={c.feature} className="grid grid-cols-12 items-center gap-2 text-xs">
                      <div className="col-span-5 font-mono-code truncate" title={c.feature}>
                        {c.feature}
                        <span className="text-[var(--text-muted)] ml-1">({c.value})</span>
                      </div>
                      <div className="col-span-5 h-2 bg-[var(--bg-canvas)] border border-[var(--border-hairline)]">
                        <div
                          className="h-full"
                          style={{
                            width: `${widthPct}%`,
                            backgroundColor: pos ? "#EF4444" : "#10B981",
                          }}
                        />
                      </div>
                      <div
                        className={`col-span-2 text-right font-mono-code text-[11px] ${
                          pos ? "text-[#EF4444]" : "text-[#10B981]"
                        }`}
                      >
                        {pos ? "+" : ""}
                        {c.contribution.toFixed(3)}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Dependency Diffs if present */}
            {selectedPr.dependency_diffs.length > 0 && (
              <div>
                <div className="text-[11px] font-mono-code uppercase text-[#F59E0B] mb-2">
                  Dependency Diffs Detected
                </div>
                <div className="space-y-2">
                  {selectedPr.dependency_diffs.map((d, i) => (
                    <div key={i} className="p-2.5 border border-[#F59E0B]/40 bg-[var(--bg-canvas)] text-xs font-mono-code">
                      <div className="flex justify-between">
                        <span className="text-[#F59E0B]">{d.package}</span>
                        <span>
                          {d.old_version} → {d.new_version} ({d.semver_bump_type})
                        </span>
                      </div>
                      <div className="text-[11px] text-[var(--text-secondary)] mt-1 font-sans">
                        {d.release_note_excerpt}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Simulated GitHub PR Bot Markdown Preview */}
            <div>
              <div className="text-[11px] font-mono-code uppercase text-[var(--text-muted)] mb-2">
                GitHub PR Bot Comment Preview
              </div>
              <pre className="p-3 border border-[var(--border-hairline)] bg-[var(--bg-canvas)] text-[11px] font-mono-code whitespace-pre-wrap text-[var(--text-secondary)]">
                {selectedPr.github_bot_markdown}
              </pre>
            </div>
          </>
        ) : (
          <div className="text-xs text-[var(--text-muted)]">Select a pull request to inspect risk attribution.</div>
        )}
      </div>
    </div>
  );
}
