"""One-shot model calls through Claude Code (`claude -p`), with no tools and no user settings.

Used for the benchmark's label matching and the memory probes, never for coding (coding runs
through qls agent sessions).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

from .study import StudyError


def claude_bin() -> str:
    c = os.environ.get("QLS_CLAUDE") or shutil.which("claude")
    if not c:
        raise StudyError("Claude Code (`claude`) not found on PATH; set QLS_CLAUDE.")
    return c


def ask(prompt: str, model: str = "opus", timeout: int = 900) -> dict:
    cmd = [claude_bin(), "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
           "--output-format", "json", "--no-session-persistence"]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("QLS_", "CLAUDE_CODE", "CLAUDECODE", "VSCODE"))}
    proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, env=env)
    if proc.returncode != 0:
        raise StudyError(f"claude -p failed ({proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}")
    try:
        out = json.loads(proc.stdout)
    except ValueError as exc:
        raise StudyError(f"claude -p returned no JSON: {proc.stdout[-400:]}") from exc
    if out.get("is_error"):
        raise StudyError(f"claude -p error: {out.get('result')}")
    return {"text": out.get("result") or "", "cost_usd": out.get("total_cost_usd"), "model": model,
            "duration_ms": out.get("duration_ms")}


def parse_json(text: str):
    """The first JSON object or array in a reply (models sometimes wrap it in a code fence)."""
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    body = m.group(1) if m else text
    start = min([i for i in (body.find("{"), body.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise StudyError(f"No JSON in reply: {text[:300]}")
    dec = json.JSONDecoder()
    obj, _ = dec.raw_decode(body[start:])
    return obj
