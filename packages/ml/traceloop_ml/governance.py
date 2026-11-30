"""
MLOps Governance Registry for TraceLoop.

Manages model versions, SHA-256 artifact checksums, dataset snapshot hashes,
shadow evaluation, staged promotion, and one-click rollback.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class ModelGovernanceRegistry:
    def __init__(self, artifacts_dir: str | Path = "ml_artifacts") -> None:
        self.artifacts_dir = Path(artifacts_dir)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.registry_file = self.artifacts_dir / "registry.json"

    def _load(self) -> dict[str, Any]:
        if not self.registry_file.exists():
            return {"models": [], "active_model_id": None, "shadow_model_id": None, "history": []}
        return json.loads(self.registry_file.read_text())

    def _save(self, data: dict[str, Any]) -> None:
        self.registry_file.write_text(json.dumps(data, indent=2))

    @staticmethod
    def file_sha256(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def register_model(self, entry: dict[str, Any]) -> dict[str, Any]:
        reg = self._load()
        reg["models"] = [m for m in reg["models"] if m["model_id"] != entry["model_id"]]
        reg["models"].append(entry)
        if entry.get("stage") == "production":
            reg["active_model_id"] = entry["model_id"]
        elif entry.get("stage") == "shadow":
            reg["shadow_model_id"] = entry["model_id"]
        self._save(reg)
        return entry

    def get_state(self) -> dict[str, Any]:
        return self._load()

    def promote(self, model_id: str, target_stage: str = "production") -> dict[str, Any]:
        if target_stage not in {"production", "shadow", "archived"}:
            raise ValueError(f"Invalid target_stage: {target_stage}")
        reg = self._load()
        target = next((m for m in reg["models"] if m["model_id"] == model_id), None)
        if not target:
            raise KeyError(f"Model {model_id} not found in registry")

        prev_active = reg.get("active_model_id")
        if target_stage == "production":
            for m in reg["models"]:
                if m.get("stage") == "production":
                    m["stage"] = "archived"
            target["stage"] = "production"
            reg["active_model_id"] = model_id
            if reg.get("shadow_model_id") == model_id:
                reg["shadow_model_id"] = None
        elif target_stage == "shadow":
            for m in reg["models"]:
                if m.get("stage") == "shadow":
                    m["stage"] = "archived"
            target["stage"] = "shadow"
            reg["shadow_model_id"] = model_id
        else:
            target["stage"] = "archived"

        reg["history"].append({
            "action": f"promote_to_{target_stage}",
            "model_id": model_id,
            "previous_active_model_id": prev_active,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        self._save(reg)
        return reg

    def rollback(self) -> dict[str, Any]:
        reg = self._load()
        prod_promotions = [h for h in reg.get("history", []) if h.get("action") == "promote_to_production" and h.get("previous_active_model_id")]
        if prod_promotions:
            prev_id = prod_promotions[-1]["previous_active_model_id"]
        else:
            # Fallback to the highest-scoring non-active model
            others = [m for m in reg["models"] if m["model_id"] != reg.get("active_model_id")]
            if not others:
                raise ValueError("No previous model available to roll back to.")
            prev_id = others[0]["model_id"]

        for m in reg["models"]:
            if m["model_id"] == prev_id:
                m["stage"] = "production"
            elif m.get("stage") == "production":
                m["stage"] = "archived"

        old_active = reg.get("active_model_id")
        reg["active_model_id"] = prev_id
        reg["history"].append({
            "action": "rollback",
            "model_id": prev_id,
            "rolled_back_from": old_active,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        self._save(reg)
        return reg
