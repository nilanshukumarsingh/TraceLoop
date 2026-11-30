from __future__ import annotations

import hashlib
import re
from typing import Any

# Matches JS/TS frames: "at fnName (src/auth/tokenParser.ts:14:21)" or "at src/auth/tokenParser.ts:14:21"
JS_FRAME_RE = re.compile(r"at\s+(?:(?P<symbol>[\w.$<>]+)\s+\()?(?P<file>[^\s():]+):(?P<line>\d+)(?::\d+)?\)?")
# Matches Python frames: 'File "app/main.py", line 42, in handler'
PY_FRAME_RE = re.compile(r'File\s+"(?P<file>[^"]+)",\s+line\s+(?P<line>\d+),\s+in\s+(?P<symbol>[\w.<>]+)')


def parse_stack_trace(stack_trace: str) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    for raw_line in stack_trace.splitlines():
        line = raw_line.strip()
        m = JS_FRAME_RE.search(line) or PY_FRAME_RE.search(line)
        if m:
            file_path = m.group("file").replace("\\", "/")
            # Strip absolute container prefixes to repo-relative paths
            for prefix in ("/app/", "/usr/src/app/", "packages/target-demo-service/"):
                if prefix in file_path:
                    file_path = file_path.split(prefix, 1)[-1]
            frames.append({
                "file": file_path,
                "symbol": m.group("symbol") or "<anonymous>",
                "line": int(m.group("line")),
            })
    return frames


def compute_error_signature(error_type: str, message: str, frames: list[dict[str, Any]]) -> str:
    # Normalize variable numbers/UUIDs/timestamps in message
    norm_msg = re.sub(r"\b[0-9a-f]{8}-[0-9a-f-]{27}\b", "<UUID>", message, flags=re.I)
    norm_msg = re.sub(r"\b\d+\b", "<N>", norm_msg)
    top_frames = "|".join(f"{f['file']}:{f['symbol']}" for f in frames[:3])
    payload = f"{error_type}::{norm_msg[:160]}::{top_frames}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"sig_{digest}"
