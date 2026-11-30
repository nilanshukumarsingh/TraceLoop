"""
End-to-End Verification Script for Live TraceLoop Stack.

Verifies:
1. FastAPI (:8000), Demo Service (:8080), and Next.js 16 (:3000) health & all 5 UI routes
2. HMAC-SHA256 signed GitHub PR webhook ingestion & package.json diff parsing
3. Live fault injection on Demo Service -> Error Ingestion -> Reactive S(c,e) Correlation
4. Live 15-scenario Benchmark & Ablation Runner (Precision@1, Precision@3, MRR)
5. MLOps Governance Promote & Rollback
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sys
import urllib.error
import urllib.request

API = "http://localhost:8000"
DEMO = "http://localhost:8080"
WEB = "http://localhost:3000"
SECRET = b"traceloop_dev_secret"


def _req(url: str, method: str = "GET", body: bytes | None = None, headers: dict[str, str] | None = None) -> tuple[int, str]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def main() -> int:
    print("1. Checking service health...")
    for name, url in [("API", f"{API}/health"), ("Demo Service", f"{DEMO}/healthz")]:
        code, body = _req(url)
        assert code == 200, f"{name} returned {code}: {body}"
        print(f"   [OK] {name}: {body}")

    print("2. Checking Next.js 16 routes...")
    for route in ["/", "/pull-requests", "/incidents", "/mlops", "/benchmarks"]:
        code, _ = _req(f"{WEB}{route}")
        assert code == 200, f"Next.js route {route} returned {code}"
        print(f"   [OK] GET {WEB}{route} -> 200")

    print("3. Testing HMAC-SHA256 GitHub webhook...")
    gh_payload = json.dumps({
        "repository": {"full_name": "traceloop-org/target-demo-service"},
        "pull_request": {
            "number": 999,
            "title": "chore(deps): bump test-lib to 1.3.0",
            "user": {"login": "verify-bot"},
            "head": {"ref": "deps/test-lib-1.3.0", "sha": "verifysha999"},
            "state": "open",
            "additions": 2,
            "deletions": 2,
        },
        "files": [{
            "filename": "package.json",
            "additions": 1,
            "deletions": 1,
            "patch": '@@ -5,1 +5,1 @@\n-    "test-lib": "^1.2.0"\n+    "test-lib": "^1.3.0"',
        }],
    }).encode("utf-8")
    sig = "sha256=" + hmac.new(SECRET, gh_payload, hashlib.sha256).hexdigest()
    code, body = _req(
        f"{API}/webhooks/github",
        method="POST",
        body=gh_payload,
        headers={"Content-Type": "application/json", "X-GitHub-Event": "pull_request", "X-Hub-Signature-256": sig},
    )
    assert code == 200, f"GitHub webhook failed ({code}): {body}"
    print(f"   [OK] Webhook ingested: {body}")

    print("4. Triggering live fault SCEN-02 on Demo Service -> TraceLoop Correlation...")
    code, body = _req(f"{DEMO}/api/scenarios/trigger/SCEN-02", method="POST")
    assert code == 200, f"Demo trigger failed ({code}): {body}"
    trig = json.loads(body)
    err_id = trig["traceloop_ingestion"]["error_id"]
    code, corr_body = _req(f"{API}/v1/correlate/error/{err_id}?lookback_hours=72&top_k=5", method="POST")
    assert code == 200, f"Correlation failed ({code}): {corr_body}"
    corr = json.loads(corr_body)
    top_pr = corr["candidates"][0]["pr_number"]
    assert top_pr == 102, f"Expected PR #102 at rank 1 for SCEN-02, got PR #{top_pr}"
    print(f"   [OK] SCEN-02 correlated to PR #{top_pr} (S={corr['candidates'][0]['composite_score']})")

    print("5. Running live 15-scenario benchmark & ablation...")
    code, eval_body = _req(f"{API}/v1/eval/run?live_http=true", method="POST")
    assert code == 200, f"Eval failed ({code}): {eval_body}"
    ev = json.loads(eval_body)
    print(f"   [OK] Summary: {json.dumps(ev['summary'])}")
    assert ev["summary"]["precision_at_1"] == 1.0, f"Expected Precision@1 == 1.0, got {ev['summary']}"

    print("6. Testing MLOps Promote & Rollback...")
    code, _ = _req(
        f"{API}/v1/mlops/promote",
        method="POST",
        body=json.dumps({"model_id": "logreg-baseline-v1", "target_stage": "production"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert code == 200
    code, rb_body = _req(f"{API}/v1/mlops/rollback", method="POST")
    assert code == 200
    rb = json.loads(rb_body)
    assert rb["active_model_id"] == "lightgbm-calibrated-v1"
    print(f"   [OK] Rollback restored active model: {rb['active_model_id']}")

    print("\nALL TRACELOOP END-TO-END CHECKS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
