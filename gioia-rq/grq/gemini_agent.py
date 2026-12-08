"""Gemini as a drop-in for the `claude -p` agent sessions that qls runs.

qls starts each coding session as `$QLS_CLAUDE -p --model M --mcp-config FILE --output-format stream-json ...`
with the task prompt on stdin, and reads `system/init` and `result` lines from stdout. This program takes
the same arguments, connects to the same qls MCP server (so every rule, quote check and checkpoint
still applies), and drives Gemini through those tools with function calling.

    grq-gemini-agent --version
    grq-gemini-agent -p --model gemini-2.5-pro --mcp-config .mcp.json < prompt

Needs GEMINI_API_KEY (or GOOGLE_API_KEY). GRQ_GEMINI_MODEL picks the model when qls passes a Claude
alias such as "opus"; GRQ_GEMINI_MAX_TURNS caps the model turns per session (default 400).
"""

from __future__ import annotations

import asyncio
import importlib.metadata as md
import json
import os
import sys
import time

DEFAULT_MODEL = "gemini-2.5-pro"
SYSTEM = (
    "You are a qualitative researcher doing Gioia-method coding. You work only through the qls tools: "
    "read what the task asks you to read, record your analysis with the tools, and quote the transcripts "
    "exactly. Keep calling tools until the task is complete; then reply with a short summary of what you did. "
    "Never invent quotes or tool results."
)


def gemini_model(requested: str | None) -> str:
    """A Gemini model id: the requested one if it is a Gemini model, else GRQ_GEMINI_MODEL or the default."""
    if requested and requested.startswith("gemini"):
        return requested
    return os.environ.get("GRQ_GEMINI_MODEL") or DEFAULT_MODEL


def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


def _clean_schema(schema: dict) -> dict:
    """JSON schema as Gemini accepts it: drop keys it rejects, keep the rest."""
    if isinstance(schema, dict):
        return {k: _clean_schema(v) for k, v in schema.items() if k not in ("$schema", "additionalProperties", "title")}
    if isinstance(schema, list):
        return [_clean_schema(x) for x in schema]
    return schema


def _tool_text(result) -> str:
    parts = []
    for c in getattr(result, "content", None) or []:
        t = getattr(c, "text", None)
        parts.append(t if t is not None else json.dumps(c.model_dump() if hasattr(c, "model_dump") else str(c), default=str))
    sc = getattr(result, "structured_content", None) or getattr(result, "structuredContent", None)
    if not parts and sc is not None:
        parts.append(json.dumps(sc, ensure_ascii=False, default=str))
    return "\n".join(parts) or "(no output)"


def _client():
    from google import genai

    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise SystemExit("GEMINI_API_KEY is not set.")
    return genai.Client(api_key=key)


async def _generate(client, model, contents, config, tries: int = 6):
    delay = 5.0
    for i in range(tries):
        try:
            return await client.aio.models.generate_content(model=model, contents=contents, config=config)
        except Exception as exc:  # noqa: BLE001 - retry rate limits and server errors
            code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
            if i == tries - 1 or (code is not None and int(code) not in (429, 500, 502, 503, 504)):
                raise
            _emit({"type": "system", "subtype": "retry", "error": str(exc)[:300], "wait_s": delay})
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)


async def run(prompt: str, mcp_config: dict, model: str, max_turns: int, client=None) -> dict:
    from google.genai import types
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    client = client or _client()
    (name, srv), = mcp_config["mcpServers"].items()
    params = StdioServerParameters(command=srv["command"], args=srv.get("args", []),
                                   env={**os.environ, **(srv.get("env") or {})})
    t0 = time.time()
    async with stdio_client(params, errlog=sys.__stderr__) as (r, w):
        async with ClientSession(r, w) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            _emit({"type": "system", "subtype": "init", "model": model, "tools": [f"mcp__{name}__{t.name}" for t in tools]})
            decls = [types.FunctionDeclaration(name=t.name, description=(t.description or "")[:4000],
                                               parameters_json_schema=_clean_schema(t.input_schema or {"type": "object"}))
                     for t in tools]
            config = types.GenerateContentConfig(
                system_instruction=SYSTEM, tools=[types.Tool(function_declarations=decls)],
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
            contents = [types.Content(role="user", parts=[types.Part.from_text(text=prompt)])]
            final, turns, subtype = "", 0, "success"
            while True:
                if turns >= max_turns:
                    subtype = "error_max_turns"
                    break
                turns += 1
                resp = await _generate(client, model, contents, config)
                cand = (resp.candidates or [None])[0]
                if cand is None or cand.content is None:
                    final = f"model returned no content ({getattr(cand, 'finish_reason', None)})"
                    subtype = "error_during_execution"
                    break
                contents.append(cand.content)
                calls = [p.function_call for p in cand.content.parts or [] if p.function_call]
                text = "".join(p.text for p in cand.content.parts or [] if p.text and not getattr(p, "thought", False))
                _emit({"type": "assistant", "turn": turns, "text": text,
                       "tool_calls": [{"name": c.name, "args": dict(c.args or {})} for c in calls]})
                if not calls:
                    final = text
                    break
                replies = []
                for c in calls:
                    try:
                        out = _tool_text(await session.call_tool(c.name, dict(c.args or {})))
                    except Exception as exc:  # noqa: BLE001 - the model sees the error and can correct itself
                        out = json.dumps({"ok": False, "error": str(exc)})
                    _emit({"type": "user", "tool_result": {"name": c.name, "output": out[:2000]}})
                    replies.append(types.Part.from_function_response(name=c.name, response={"result": out}))
                contents.append(types.Content(role="user", parts=replies))
    return {"type": "result", "subtype": subtype, "is_error": subtype != "success", "num_turns": turns,
            "duration_ms": int((time.time() - t0) * 1000), "total_cost_usd": None, "result": final}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--version" in args:
        try:
            v = md.version("google-genai")
        except md.PackageNotFoundError:
            v = "?"
        print(f"grq-gemini-agent (google-genai {v})")
        return 0

    def opt(flag: str) -> str | None:
        return args[args.index(flag) + 1] if flag in args and args.index(flag) + 1 < len(args) else None

    cfg_path = opt("--mcp-config")
    if not cfg_path:
        print("grq-gemini-agent: --mcp-config is required", file=sys.stderr)
        return 2
    with open(cfg_path, encoding="utf-8") as f:
        mcp_config = json.load(f)
    prompt = sys.stdin.read()
    model = gemini_model(opt("--model"))
    try:
        res = asyncio.run(run(prompt, mcp_config, model, int(os.environ.get("GRQ_GEMINI_MAX_TURNS", "400"))))
    except BaseException as exc:  # noqa: BLE001 - report as a failed session, like claude -p does
        while isinstance(exc, BaseExceptionGroup) and exc.exceptions:   # anyio wraps the real error
            exc = exc.exceptions[0]
        res = {"type": "result", "subtype": "error_during_execution", "is_error": True, "num_turns": 0,
               "duration_ms": 0, "total_cost_usd": None, "result": f"{type(exc).__name__}: {str(exc)[:1000]}"}
    _emit(res)
    return 1 if res["is_error"] else 0


if __name__ == "__main__":
    sys.exit(main())
