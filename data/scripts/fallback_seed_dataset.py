"""
Local Fallback Seed Dataset Generator for TraceLoop.

Generates a realistic, time-ordered 10,000-row commit + PR + dependency-diff
dataset modeled on Kamei et al. Just-in-Time (JIT) defect prediction features
and empirical npm breaking-change distributions (Venturini et al.).

Used automatically when remote dataset mirrors (GitHub / Hugging Face) are
unreachable or offline.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

DEFAULT_ROWS = 10_000
DEFAULT_SEED = 42


def generate_fallback_seed_dataset(
    n_rows: int = DEFAULT_ROWS,
    seed: int = DEFAULT_SEED,
) -> pd.DataFrame:
    """
    Generate a deterministic, time-ordered 10,000-row commit + PR + dependency-diff
    dataset modeled on Kamei JIT defect features.
    """
    rng = np.random.default_rng(seed)

    # Strict monotonic commit timestamps starting 2023-01-01 UTC (~15 min spacing + jitter)
    base_ts = 1672531200
    deltas = rng.integers(300, 1800, size=n_rows)
    commit_timestamp = base_ts + np.cumsum(deltas)

    # Kamei JIT commit & developer history features (heavy-tailed lognormal / negative-binomial-like)
    la = np.round(np.clip(rng.lognormal(mean=3.1, sigma=1.15, size=n_rows), 1.0, 2500.0), 2)
    ld = np.round(np.clip(rng.lognormal(mean=2.3, sigma=1.20, size=n_rows), 0.0, 1800.0), 2)
    lt = np.round(np.clip(la + ld + rng.lognormal(mean=3.8, sigma=1.0, size=n_rows), 5.0, 15000.0), 2)

    nf = np.clip(rng.poisson(lam=3.2, size=n_rows) + 1, 1, 60)
    nd = np.clip(np.minimum(nf, rng.poisson(lam=1.6, size=n_rows) + 1), 1, 25)
    entropy = np.round(np.clip(np.log1p(nf) * rng.uniform(0.35, 0.95, size=n_rows), 0.0, 4.5), 4)

    exp = np.round(np.clip(rng.gamma(shape=2.2, scale=18.0, size=n_rows), 1.0, 200.0), 2)
    rexp = np.round(np.clip(exp * rng.uniform(0.25, 0.75, size=n_rows), 0.5, 120.0), 2)
    nuc = np.clip(rng.poisson(lam=2.8, size=n_rows), 0, 50)

    structural_complexity = np.round(np.log1p(lt * nf * 0.25), 4)

    # Dependency-diff context (semver_bump: none, patch, minor, major)
    touches_dep = rng.random(n_rows) < 0.30
    dep_count = np.where(touches_dep, rng.integers(1, 7, size=n_rows), 0)

    semver_bump = np.full(n_rows, "none", dtype=object)
    major_bumps = np.zeros(n_rows, dtype=int)
    minor_bumps = np.zeros(n_rows, dtype=int)
    patch_bumps = np.zeros(n_rows, dtype=int)
    non_semver_risk = np.zeros(n_rows, dtype=float)

    dep_indices = np.where(touches_dep)[0]
    bump_draws = rng.random(len(dep_indices))
    for idx, r in zip(dep_indices, bump_draws):
        c = int(dep_count[idx])
        if r < 0.18:
            semver_bump[idx] = "major"
            major_bumps[idx] = rng.integers(1, max(2, c))
            minor_bumps[idx] = max(0, c - major_bumps[idx])
            non_semver_risk[idx] = round(float(rng.uniform(0.60, 0.95)), 4)
        elif r < 0.52:
            semver_bump[idx] = "minor"
            minor_bumps[idx] = rng.integers(1, max(2, c))
            patch_bumps[idx] = max(0, c - minor_bumps[idx])
            non_semver_risk[idx] = round(float(rng.uniform(0.35, 0.85)), 4)
        else:
            semver_bump[idx] = "patch"
            patch_bumps[idx] = c
            non_semver_risk[idx] = round(float(rng.uniform(0.05, 0.35)), 4)

    has_lockfile_change = (dep_count > 0).astype(int)

    # CI & coverage signals with realistic missingness
    has_coverage = (rng.random(n_rows) < 0.80).astype(int)
    has_review_meta = (rng.random(n_rows) < 0.86).astype(int)
    reviewer_count = np.where(has_review_meta == 1, rng.integers(1, 5, size=n_rows), np.nan)

    # Latent defect log-odds driven by Kamei JIT + dependency + CI signals
    raw_cov_delta = rng.normal(loc=0.25, scale=1.6, size=n_rows)
    ci_prob_fail = np.clip(
        0.05 + 0.04 * (nf > 6) + 0.08 * (semver_bump == "major") + 0.05 * (raw_cov_delta < -1.0),
        0.02,
        0.60,
    )
    ci_passed = (rng.random(n_rows) >= ci_prob_fail).astype(int)
    ci_failed = 1 - ci_passed

    logit = (
        -2.35
        + 0.38 * np.log1p(la / 25.0)
        + 0.22 * np.log1p(ld / 15.0)
        + 0.30 * np.log1p(nf / 3.0)
        + 0.25 * entropy
        + 0.20 * np.log1p(nuc / 2.0)
        - 0.32 * np.log1p(exp / 20.0)
        - 0.18 * np.log1p(rexp / 10.0)
        + 0.85 * non_semver_risk
        + 0.65 * (semver_bump == "major").astype(float)
        + 0.35 * (semver_bump == "minor").astype(float)
        + 1.15 * ci_failed
        - 0.28 * np.where(has_coverage == 1, raw_cov_delta, 0.0)
        + rng.normal(0.0, 0.35, size=n_rows)
    )
    prob_bug = 1.0 / (1.0 + np.exp(-logit))
    buggy = (rng.random(n_rows) < prob_bug).astype(int)

    coverage_delta = np.where(has_coverage == 1, np.round(raw_cov_delta, 3), np.nan)

    df = pd.DataFrame({
        "source": "fallback_seed_kamei_jit",
        "commit_timestamp": commit_timestamp.astype(int),
        "la": la,
        "ld": ld,
        "lt": lt,
        "nd": nd.astype(float),
        "nf": nf.astype(float),
        "entropy": entropy,
        "nuc": nuc.astype(float),
        "exp": exp,
        "rexp": rexp,
        "structural_complexity": structural_complexity,
        "semver_bump": semver_bump,
        "dep_count": dep_count.astype(int),
        "major_bumps": major_bumps,
        "minor_bumps": minor_bumps,
        "patch_bumps": patch_bumps,
        "has_lockfile_change": has_lockfile_change,
        "non_semver_risk_score": non_semver_risk,
        "has_coverage": has_coverage,
        "coverage_delta": coverage_delta,
        "has_review_meta": has_review_meta,
        "reviewer_count": reviewer_count,
        "ci_passed": ci_passed,
        "ci_failed": ci_failed,
        "buggy": buggy,
        "fix_bug": buggy,
    })

    return df.sort_values("commit_timestamp", kind="mergesort").reset_index(drop=True)


if __name__ == "__main__":
    sample = generate_fallback_seed_dataset()
    print(f"Generated {len(sample)} rows, positive_rate={sample['buggy'].mean():.4f}")
