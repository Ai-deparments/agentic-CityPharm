"""Model access.

AnthropicLLM   the Claude API with the company's own API key — every real install.
ClaudeCodeLLM  Claude Code (`claude -p`) signed in with a Claude subscription on this computer — testing only.
ScriptedLLM    fixed replies for tests and demos.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..resolver import LONG_PROMPTS, NO_EFFORT, PRICES, WEB_SEARCH_PRICE


# Sites whose terms forbid automated access: the web tools may show their search results, never open their pages
# (hh.uz is reached through its official API instead, LinkedIn through links a person opens). Subdomains included.
NO_FETCH = ("linkedin.com", "hh.uz", "hh.ru")


@dataclass
class LLMReply:
    content: List[Dict[str, Any]]          # blocks as dicts: {"type": "text"|"tool_use"|"thinking", ...}
    stop_reason: str
    usage: Dict[str, int] = field(default_factory=dict)
    model: str = ""
    cost: Optional[float] = None           # set when the price is not per token (a subscription run costs $0 extra)
    sources: List[Dict[str, str]] = field(default_factory=list)   # web pages the answer used: [{"url", "title"}]
    web_calls: List[Dict[str, Any]] = field(default_factory=list)  # searches/reads the model did itself: [{"name", "input"}]

    @property
    def text(self) -> str:
        return "".join(b.get("text", "") for b in self.content if b.get("type") == "text").strip()

    @property
    def tool_calls(self) -> List[Dict[str, Any]]:
        return [b for b in self.content if b.get("type") == "tool_use"]


def cost_usd(model: str, usage: Dict[str, int]) -> float:
    if model not in PRICES:
        return 0.0
    pin, pout, pread, pwrite = PRICES[model]
    if model in LONG_PROMPTS:
        limit, card = LONG_PROMPTS[model]
        if sum(usage.get(k, 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")) > limit:
            pin, pout, pread, pwrite = card
    return (usage.get("input_tokens", 0) * pin + usage.get("output_tokens", 0) * pout
            + usage.get("cache_read_input_tokens", 0) * pread + usage.get("cache_creation_input_tokens", 0) * pwrite) / 1e6


EFFORT = {"T1": "low", "T2": "medium", "T3": "high"}   # how hard each tier thinks (not on NO_EFFORT models: Haiku 4.5)


class AnthropicLLM:
    """Claude via the official SDK. System prompt and tools are cached; thinking is left at the model default (adaptive)."""

    def __init__(self, api_key: Optional[str] = None, max_tokens: int = 16000):   # adaptive thinking counts against max_tokens
        import anthropic  # imported here so planning/tests work without the SDK
        # explicit, not the SDK's silent defaults: how long one model call may take, and how often a failed one
        # (connection, 429, 5xx) is retried with backoff before the question fails
        self.client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"),
                                          timeout=float(os.environ.get("ANTHROPIC_TIMEOUT") or 600),
                                          max_retries=int(os.environ.get("ANTHROPIC_MAX_RETRIES") or 2))
        self.max_tokens = max_tokens

    def read_image(self, model: str, tier: str, media_type: str, data: str, prompt: str) -> Dict[str, Any]:
        """What a picture says, as text (runtime/attachments.py): the picture and `prompt`, no tools."""
        resp = self.client.messages.create(model=model, max_tokens=self.max_tokens, messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}},
            {"type": "text", "text": prompt}]}])
        usage = {k: getattr(resp.usage, k, 0) or 0 for k in USAGE_KEYS}
        return {"text": "".join(b.text for b in resp.content if getattr(b, "type", "") == "text"), "usage": usage, "model": model}

    def complete(self, model: str, tier: str, system: List[Dict[str, Any]], messages: List[Dict[str, Any]],
                 tools: List[Dict[str, Any]], web: bool = False) -> LLMReply:
        extra: Dict[str, Any] = {}
        if tier in EFFORT and model not in NO_EFFORT:
            extra["output_config"] = {"effort": EFFORT[tier]}
        if tools:
            tools = sorted(tools, key=lambda t: t["name"])           # stable order keeps the cache warm
            tools[-1] = {**tools[-1], "cache_control": {"type": "ephemeral"}}
        kwargs: Dict[str, Any] = {"model": model, "max_tokens": self.max_tokens, "system": system, "messages": messages}
        if web:                                   # server tools: Anthropic searches and fetches, results come with citations
            basic = model.startswith("claude-haiku")
            tools = list(tools or []) + [
                {"type": "web_search_20250305" if basic else "web_search_20260209", "name": "web_search", "max_uses": 5},
                {"type": "web_fetch_20250910" if basic else "web_fetch_20260209", "name": "web_fetch", "max_uses": 5,
                 "blocked_domains": list(NO_FETCH)}]
        if tools:
            kwargs["tools"] = tools
        if extra:
            kwargs["extra_body"] = extra
        resp = self.client.messages.create(**kwargs)
        usage = {k: getattr(resp.usage, k, 0) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}
        searches = getattr(getattr(resp.usage, "server_tool_use", None), "web_search_requests", 0) or 0
        cost = cost_usd(model, usage) + searches * WEB_SEARCH_PRICE if searches else None   # searches are billed on top
        content = [b.model_dump(exclude_none=True) for b in resp.content]
        web_calls = [{"name": b["name"], "input": b.get("input") or {}} for b in content      # not the code runs of dynamic filtering
                     if b.get("type") == "server_tool_use" and b.get("name") in ("web_search", "web_fetch")]
        return LLMReply(content=content, stop_reason=resp.stop_reason or "", usage=usage, model=model, cost=cost,
                        sources=web_sources(content), web_calls=web_calls)


def web_sources(content: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """The pages an API answer relied on: its citations first, else the search results it was given."""
    seen: Dict[str, Dict[str, str]] = {}
    for b in content:
        for c in (b.get("citations") or []) if b.get("type") == "text" else []:
            if c.get("url") and c["url"] not in seen:
                seen[c["url"]] = {"url": c["url"], "title": c.get("title") or ""}
    if not seen:
        for b in content:
            if b.get("type") == "web_search_tool_result" and isinstance(b.get("content"), list):
                for r in b["content"]:
                    if r.get("url") and r["url"] not in seen:
                        seen[r["url"]] = {"url": r["url"], "title": r.get("title") or ""}
    return list(seen.values())


class ScriptedLLM:
    """Returns prepared replies in order. Each reply is either text or a list of tool calls.

    ScriptedLLM([{"tool": "pos:sales_summary", "input": {}}, "Bugun 12 dona sotildi."])
    """

    def __init__(self, script: List[Any]):
        self.script = list(script)
        self.calls: List[Dict[str, Any]] = []

    def read_image(self, model, tier, media_type, data, prompt) -> Dict[str, Any]:
        self.calls.append({"model": model, "image": media_type, "prompt": prompt})
        return {"text": str(self.script.pop(0)) if self.script else "", "usage": {"input_tokens": 100, "output_tokens": 20}, "model": model}

    def complete(self, model, tier, system, messages, tools, web: bool = False) -> LLMReply:
        self.calls.append({"model": model, "system": system, "messages": messages, "tools": [t["name"] for t in tools], "web": web})
        if not self.script:
            return LLMReply([{"type": "text", "text": "(no more scripted replies)"}], "end_turn", {}, model)
        step = self.script.pop(0)
        if isinstance(step, str):
            return LLMReply([{"type": "text", "text": step}], "end_turn", {"input_tokens": 100, "output_tokens": 20}, model)
        steps = step if isinstance(step, list) else [step]
        blocks = [{"type": "tool_use", "id": f"call_{len(self.calls)}_{i}", "name": s["tool"].replace(":", "__"), "input": s.get("input", {})}
                  for i, s in enumerate(steps)]
        return LLMReply(blocks, "tool_use", {"input_tokens": 100, "output_tokens": 20}, model)


# ------------------------------------------------------------------ Claude Code with a subscription (testing only)

# T1 uses Sonnet here: through this JSON-reply bridge Haiku skipped its tools and claimed the systems were down (live test,
# 28.09.2026, 6 of 6 runs), while Sonnet used them correctly. With an API key T1 stays on Haiku with native tool calls, and a
# subscription is not billed per token, so the stronger model costs nothing extra while testing.
TIER_ALIAS = {"T1": "sonnet", "T2": "sonnet", "T3": "sonnet"}     # Sonnet for every agent, as TIER_MODELS
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


class ClaudeCodeError(RuntimeError):
    def __init__(self, message: str, code: str = "cc.error"):
        super().__init__(message)
        self.code = code


def find_claude(explicit: Optional[str] = None) -> Optional[str]:
    for candidate in (explicit, os.environ.get("CLAUDE_CODE_BIN"), shutil.which("claude"),
                      str(Path.home() / ".local" / "bin" / "claude"), str(Path.home() / ".claude" / "local" / "claude"), "/opt/homebrew/bin/claude", "/usr/local/bin/claude"):
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


# What a `claude` subprocess may see of this process's environment: only what it needs to run and reach the internet.
# The services load the company's whole .env (bot tokens, the recruiter's Telegram session, hh keys, the database), and
# none of it may reach the model's process; no API key either (the subscription login is used).
CLAUDE_ENV = ("HOME", "PATH", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR", "USER", "LOGNAME", "SHELL", "TERM",
              "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy",
              "http_proxy", "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
              # a subscription sign-in made by `claude setup-token`, given through the unit's EnvironmentFile (600) on
              # servers where nobody signs `claude` in interactively for the app's user; only passed when it is set
              "CLAUDE_CODE_OAUTH_TOKEN")


def clean_env() -> Dict[str, str]:
    """Environment for a `claude` subprocess: an allow-list (CLAUDE_ENV), nothing else."""
    return {k: os.environ[k] for k in CLAUDE_ENV if k in os.environ}


_WORKDIR: Optional[str] = None


def _workdir() -> str:
    """An empty folder of this process's own (mkdtemp: 700, made fresh) for `claude` to run in: no project CLAUDE.md and
    no .claude/settings.local.json anyone else could have put there is picked up."""
    global _WORKDIR
    if _WORKDIR is None or not Path(_WORKDIR).is_dir():
        _WORKDIR = tempfile.mkdtemp(prefix="hrapp-claude-")
    return _WORKDIR


def run_claude_code(prompt: str, system: str, model: str, schema: Optional[Dict[str, Any]] = None, effort: Optional[str] = None,
                    binary: Optional[str] = None, timeout: float = 600, stop_on: Optional[set] = None,
                    web: bool = False, content: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """One isolated `claude -p` call: no built-in tools, no MCP servers, only local settings (no personal hooks or
    memory), nothing saved to session history. Reads Claude Code's live event stream: when the model calls one of the
    `stop_on` tools natively, that call is taken and the process stopped (Claude Code itself does not know those tools and
    would answer "No such tool available"). Returns the final result, or {"native_calls": [...], "text": ...}.
    `content`: the user's message as blocks (a picture and its text) instead of `prompt`."""
    exe = find_claude(binary)
    if not exe:
        raise ClaudeCodeError("Claude Code is not installed on this computer", "cc.missing")
    tools = ["--tools", "WebSearch", "WebFetch", "--allowedTools", "WebSearch", "WebFetch",
             "--disallowedTools", *[f"WebFetch(domain:{p}{d})" for d in NO_FETCH for p in ("", "*.")]] if web else ["--tools", ""]
    cmd = [exe, "-p", "--output-format", "stream-json", "--verbose", "--model", model, *tools, "--strict-mcp-config",
           "--setting-sources", "local", "--no-session-persistence", "--system-prompt-file", ""]
    if content:
        cmd += ["--input-format", "stream-json"]
        prompt = json.dumps({"type": "user", "message": {"role": "user", "content": content}}, ensure_ascii=False) + "\n"
    if schema:
        cmd += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
    if effort:
        cmd += ["--effort", effort]
    fd, sys_file = tempfile.mkstemp(suffix=".md")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(system)
    cmd[cmd.index("--system-prompt-file") + 1] = sys_file
    err = tempfile.TemporaryFile()
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, env=clean_env(),
                                cwd=_workdir())
    except Exception:
        err.close()
        os.unlink(sys_file)
        raise
    timed_out = threading.Event()
    timer = threading.Timer(timeout, lambda: (timed_out.set(), proc.kill()))
    timer.start()
    result: Optional[Dict[str, Any]] = None
    web_ids: set = set()
    web_results: List[Dict[str, str]] = []
    web_calls: List[Dict[str, Any]] = []
    try:
        proc.stdin.write(prompt)
        proc.stdin.close()
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            blocks = (event.get("message") or {}).get("content") or []
            if event.get("type") == "assistant":
                web = [b for b in blocks if b.get("type") == "tool_use" and b.get("name") in ("WebSearch", "WebFetch")]
                web_ids |= {b.get("id") for b in web}
                web_calls += [{"name": "web_search" if b["name"] == "WebSearch" else "web_fetch", "input": b.get("input") or {}}
                              for b in web]
            elif event.get("type") == "user":                 # what Claude Code's own web search returned: kept as sources
                for b in blocks:
                    if b.get("type") == "tool_result" and b.get("tool_use_id") in web_ids:
                        web_results += _links(b.get("content"))
            if event.get("type") == "assistant" and stop_on:
                calls = [{"name": b["name"], "input": b.get("input") or {}} for b in blocks
                         if b.get("type") == "tool_use" and b.get("name") in stop_on]
                if calls:
                    text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
                    result = {"native_calls": calls, "text": text, "usage": (event.get("message") or {}).get("usage") or {},
                              "web_results": web_results, "web_calls": web_calls}
                    proc.kill()
                    break
            elif event.get("type") == "result":
                result = dict(event, web_results=web_results, web_calls=web_calls)
    finally:
        timer.cancel()
        proc.wait()
        os.unlink(sys_file)
    if result is None:
        err.seek(0)
        detail = err.read().decode("utf-8", errors="replace").strip()[:300]
        err.close()
        raise ClaudeCodeError(f"no answer within {int(timeout)} s" if timed_out.is_set() else detail or "no result from claude")
    err.close()
    if result.get("is_error"):
        text = str(result.get("result") or result.get("subtype") or "error")
        low = text.lower()
        code = "cc.login" if ("not logged in" in low or "/login" in low) else "cc.limit" if "limit" in low else "cc.error"
        raise ClaudeCodeError(text[:300], code)
    return result


def _links(content: Any) -> List[Dict[str, str]]:
    """Title/url pairs from a Claude Code WebSearch/WebFetch result (text or blocks), without duplicates."""
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    found = [{"title": t, "url": u} for t, u in re.findall(r'"title"\s*:\s*"([^"]{1,200})"\s*,\s*"url"\s*:\s*"(https?://[^"]+)"', text)]
    if not found:
        found = [{"title": "", "url": u.rstrip(").,") } for u in re.findall(r"https?://[^\s\"'<>]+", text)]
    seen, out = set(), []
    for f in found:
        if f["url"] not in seen:
            seen.add(f["url"])
            out.append(f)
    return out


WEB_PROTOCOL = ("\n\nTHE INTERNET\nYou can also search the internet (WebSearch) and read pages (WebFetch). Use them for anything outside "
                "the company's own systems (candidates, prices, laws, competitors), and never say you searched somewhere you did "
                f"not. Pages on {', '.join(NO_FETCH)} cannot be opened (their terms forbid it): use what their search results "
                "show, and give their links. End your answer with the links you relied on, one per line, under a sources heading in the language of your "
                "reply (Manbalar: / Источники: / Sources:).")


def _protocol(tools: List[Dict[str, Any]]) -> str:
    if not tools:
        return "HOW TO REPLY\nReply with exactly one JSON object: {\"answer\": \"<your reply to the person>\"}."
    lines = ["HOW TO WORK HERE",
             "The tools below are connected to the company's live systems and they work. Use them whenever the answer depends on",
             "data or actions they provide; never say a system is unavailable without trying its tool first.",
             "Call a tool directly, or reply {\"tool_calls\": [{\"name\": \"<tool>\", \"input\": {...}}]}; either way its result comes back next.",
             "When you have what you need, reply {\"answer\": \"<your reply to the person>\"} (no tool_calls in that reply).",
             "Never call a tool again with the same input once you have its result.",
             "", "TOOLS"]
    for t in tools:
        lines.append(f"- {t['name']}: {t.get('description', '')}\n  input: {json.dumps(t.get('input_schema') or {}, ensure_ascii=False)}")
    return "\n".join(lines)


def _schema(names: List[str]) -> Dict[str, Any]:
    # tool_calls comes first: the model writes the keys in this order, and deciding on tools first keeps it from
    # "answering" before it has looked anything up
    props: Dict[str, Any] = {}
    if names:
        props["tool_calls"] = {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string", "enum": names}, "input": {"type": "object"}}, "required": ["name", "input"]}}
    props["answer"] = {"type": "string"}
    return {"type": "object", "properties": props, "additionalProperties": False}


def _transcript(messages: List[Dict[str, Any]]) -> str:
    names: Dict[str, str] = {}
    parts: List[str] = []
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            parts.append("[Message]\n" + content)
            continue
        if m["role"] == "assistant":
            said = [b["text"] for b in content if b.get("type") == "text" and b.get("text")]
            calls = [b for b in content if b.get("type") == "tool_use"]
            names.update({b["id"]: b["name"] for b in calls})
            if said:
                parts.append("[You said]\n" + "\n".join(said))
            if calls:
                parts.append("[You called tools]\n" + json.dumps([{"name": b["name"], "input": b.get("input") or {}} for b in calls], ensure_ascii=False))
        else:
            results = [dict({"name": names.get(b.get("tool_use_id"), "?"), "result": b.get("content")}, **({"error": True} if b.get("is_error") else {}))
                       for b in content if b.get("type") == "tool_result"]
            texts = [b.get("text", "") for b in content if b.get("type") == "text"]
            if results:
                parts.append("[Tool results]\n" + json.dumps(results, ensure_ascii=False))
            if texts:
                parts.append("[Message]\n" + "\n".join(texts))
    parts.append("[Now]\nReply with one JSON object, as the rules above describe.")
    return "\n\n".join(parts)


def _clean_answer(text: str) -> str:
    """Models sometimes wrap the answer in tags or append a half-written call after it; people should see the answer only."""
    text = re.sub(r"^\s*<answer>\s*", "", text)
    return re.split(r"\s*</answer>|\s*<tool_calls", text, maxsplit=1)[0].strip()


def _json_from_text(text: str) -> Dict[str, Any]:
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            value = json.loads(m.group(0))
            if isinstance(value, dict):
                return value
        except ValueError:
            pass
    return {"answer": text}


REPLY_KEYS = ("answer", "tool_calls")


def _reply_inside(text: str) -> Optional[Dict[str, Any]]:
    """The reply object when the whole `answer` is one ({"tool_calls": [...]}, {"answer": "..."}, in a code fence or
    not): the model wrote its reply inside its own answer (2026-11-05). Text that merely holds braces is not one."""
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    if not (body.startswith("{") and body.endswith("}")):
        return None
    try:
        value = json.loads(body)
    except ValueError:
        return None
    return value if isinstance(value, dict) and set(value) & set(REPLY_KEYS) and set(value) <= set(REPLY_KEYS) else None


def _call_input(raw: Any) -> Dict[str, Any]:
    """A tool's input as an object: written as a JSON string, or wrapped as {"input": "<JSON>"}, it is unwrapped."""
    for _ in range(2):
        if isinstance(raw, dict) and set(raw) == {"input"} and isinstance(raw["input"], (str, dict)):
            raw = raw["input"]
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                return {}
    return raw if isinstance(raw, dict) else {}


class ClaudeCodeLLM:
    """Each model step runs through Claude Code (`claude -p`) signed in with the Claude subscription on this computer.

    For testing on your own machine only: a subscription is for its owner's own use, and its limits do not fit a whole
    company, so client installs use an API key. The engine keeps the loop, the per-agent tool allowlist, approvals and
    budgets exactly as with the API; Claude Code only decides the next step, in a fixed JSON shape, with its own tools off.
    """

    def __init__(self, binary: Optional[str] = None, timeout: float = 600):
        self.binary, self.timeout = binary, timeout

    def read_image(self, model: str, tier: str, media_type: str, data: str, prompt: str) -> Dict[str, Any]:
        """What a picture says, as text (runtime/attachments.py), with Claude Code's own tools off like every step."""
        out = run_claude_code("", "You copy out documents.", TIER_ALIAS.get(tier, "sonnet"), None, EFFORT.get(tier), self.binary,
                              self.timeout, content=[{"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}},
                                                     {"type": "text", "text": prompt}])
        usage = {k: int((out.get("usage") or {}).get(k) or 0) for k in USAGE_KEYS}
        return {"text": str(out.get("result") or ""), "usage": usage, "model": model}

    def complete(self, model: str, tier: str, system: List[Dict[str, Any]], messages: List[Dict[str, Any]],
                 tools: List[Dict[str, Any]], web: bool = False) -> LLMReply:
        names = [t["name"] for t in tools]
        system_text = "\n\n".join(b.get("text", "") for b in system) + "\n\n" + _protocol(tools) + (WEB_PROTOCOL if web else "")
        data = run_claude_code(_transcript(messages), system_text, TIER_ALIAS.get(tier, "sonnet"), _schema(names),
                               EFFORT.get(tier), self.binary, self.timeout, stop_on=set(names), web=web)
        if data.get("native_calls"):                            # the model called our tools the usual way
            out = {"answer": data.get("text") or "", "tool_calls": data["native_calls"]}
        else:
            out = data.get("structured_output")
            if not isinstance(out, dict):
                out = _json_from_text(str(data.get("result") or ""))
        for _ in range(2):                                      # a reply written inside its own answer
            inside = _reply_inside(str(out.get("answer") or ""))
            if inside is None:
                break
            out = {"answer": inside.get("answer") or "", "tool_calls": (out.get("tool_calls") or []) + list(inside.get("tool_calls") or [])}
        blocks: List[Dict[str, Any]] = []
        answer = _clean_answer(str(out.get("answer") or ""))
        if answer:
            blocks.append({"type": "text", "text": answer})
        done = {(b["name"], json.dumps(b.get("input") or {}, sort_keys=True))                # calls already answered
                for m in messages if m["role"] == "assistant" and isinstance(m["content"], list)
                for b in m["content"] if b.get("type") == "tool_use"}
        asked = [{"name": c["name"], "input": _call_input(c.get("input"))}
                 for c in (out.get("tool_calls") or []) if isinstance(c, dict) and c.get("name")]
        calls = [c for c in asked if (c["name"], json.dumps(c["input"], sort_keys=True)) not in done]
        blocks += [{"type": "tool_use", "id": f"cc_{uuid.uuid4().hex[:12]}", "name": c["name"], "input": c["input"]} for c in calls]
        usage = {k: int((data.get("usage") or {}).get(k) or 0) for k in USAGE_KEYS}
        cited = "http" in answer
        sources = [] if cited or calls else (data.get("web_results") or [])[:8]   # only when the answer names no links itself
        return LLMReply(blocks or [{"type": "text", "text": ""}], "tool_use" if calls else "end_turn", usage, model, cost=0.0,
                        sources=sources, web_calls=data.get("web_calls") or [])


def make_llm(org: Dict[str, Any], env: Optional[Dict[str, str]] = None):
    """The model backend a company's org.json asks for."""
    env = env if env is not None else dict(os.environ)
    llm = org.get("llm") or {}
    if llm.get("provider") == "claude-code":
        return ClaudeCodeLLM(binary=env.get("CLAUDE_CODE_BIN"))
    return AnthropicLLM(api_key=env.get(llm.get("api_key_env", "ANTHROPIC_API_KEY")))
