"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  Cpu,
  FlaskConical,
  GitPullRequest,
  Network,
  Sun,
  Moon,
  ShieldAlert,
} from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Change Graph", icon: Network },
  { href: "/pull-requests", label: "PR Risk Queue", icon: GitPullRequest },
  { href: "/incidents", label: "Incident Workbench", icon: ShieldAlert },
  { href: "/mlops", label: "MLOps & Drift", icon: Cpu },
  { href: "/benchmarks", label: "Fault & Ablation Lab", icon: FlaskConical },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [light, setLight] = useState(false);

  useEffect(() => {
    const root = document.documentElement;
    if (light) root.classList.add("light");
    else root.classList.remove("light");
  }, [light]);

  return (
    <div className="min-h-screen flex flex-col">
      {/* Top Precision Telemetry Bar */}
      <header className="h-12 border-b border-[var(--border-hairline)] bg-[var(--bg-surface)] px-4 flex items-center justify-between sticky top-0 z-30">
        <div className="flex items-center gap-6">
          <Link href="/" className="flex items-center gap-2.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-[#06B6D4] inline-block" />
            <span className="font-semibold tracking-tight text-sm">TraceLoop</span>
            <span className="text-[11px] font-mono-code px-1.5 py-0.5 border border-[var(--border-hairline)] text-[#06B6D4]">
              CHANGE GRAPH v1.0
            </span>
          </Link>

          <nav className="flex items-center gap-1">
            {NAV_ITEMS.map((item) => {
              const active = pathname === item.href;
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium transition-colors border ${
                    active
                      ? "border-[#06B6D4]/50 bg-[#06B6D4]/10 text-[#06B6D4]"
                      : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="flex items-center gap-3">
          <div className="hidden md:flex items-center gap-2 text-[11px] font-mono-code text-[var(--text-muted)]">
            <Activity className="w-3.5 h-3.5 text-[#10B981]" />
            <span>TEMPORAL-LEAKAGE GUARD: ACTIVE</span>
          </div>
          <button
            onClick={() => setLight((v) => !v)}
            className="p-1.5 border border-[var(--border-hairline)] hover:bg-[var(--bg-elevated)] text-[var(--text-secondary)]"
            title="Toggle high-contrast light/dark mode"
          >
            {light ? <Moon className="w-3.5 h-3.5" /> : <Sun className="w-3.5 h-3.5" />}
          </button>
        </div>
      </header>

      <main className="flex-1 flex flex-col">{children}</main>
    </div>
  );
}
