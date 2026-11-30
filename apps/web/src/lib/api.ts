export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

export interface FeatureContribution {
  feature: string;
  group: string;
  value: number;
  contribution: number;
}

export interface PullRequestItem {
  id: number;
  pr_number: number;
  title: string;
  author: string;
  branch: string;
  status: string;
  pr_opened_at: string;
  risk_score: number | null;
  risk_tier: "LOW" | "MEDIUM" | "HIGH" | null;
  model_version: string | null;
  feature_snapshot: Record<string, number | null>;
  feature_contributions: FeatureContribution[];
  commits: { sha: string; message: string; files: { file_path: string; la: number; ld: number; patch: string }[] }[];
  dependency_diffs: {
    package: string;
    old_version: string;
    new_version: string;
    semver_bump_type: string;
    manifest: string;
    release_note_excerpt: string;
  }[];
  ci_status: string;
  github_bot_markdown: string;
}

export interface ErrorEventItem {
  id: number;
  normalized_signature: string;
  error_type: string;
  message: string;
  service: string;
  environment: string;
  release_id: string | null;
  stack_trace: string;
  parsed_frames: { file: string; symbol: string; line: number }[];
  occurrence_count: number;
  spike_detected: boolean;
  first_seen: string;
  last_seen: string;
  feedback: { id: number; pr_id: number; verdict: string; notes: string; reviewer: string }[];
}

export interface CorrelationResponse {
  error_id: number;
  normalized_signature: string;
  lookback_hours: number;
  candidates: {
    rank: number;
    pr_id: number;
    pr_number: number;
    pr_title: string;
    author: string;
    composite_score: number;
    breakdown: { T: number; F: number; D: number; M: number };
    matched_commits: string[];
    matched_files: string[];
    matched_dependencies: Record<string, string>[];
    deployment_release_id: string | null;
  }[];
  llm_synthesis: {
    summary: string;
    primary_suspect_pr_id: number | null;
    confidence: "HIGH" | "MEDIUM" | "LOW";
    uncertainty_flag: boolean;
    uncertainty_reason: string | null;
    citations: { kind: string; identifier: string; detail: string }[];
  };
}
