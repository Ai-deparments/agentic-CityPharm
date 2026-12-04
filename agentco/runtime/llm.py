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
import time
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
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")   # kept for the free health check (provider.state)
        self.client = anthropic.Anthropic(api_key=self.api_key,
                                          timeout=float(os.environ.get("ANTHROPIC_TIMEOUT") or 600),
                                          max_retries=int(os.environ.get("ANTHROPIC_MAX_RETRIES") or 2))
        self.max_tokens = max_tokens

    def read_image(self, model: str, tier: str, media_type: str, data: str, prompt: str) -> Dict[str, Any]:
        """What a picture says, as text: the picture and `prompt`, no tools."""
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


# The subscription's long-lived token (`claude setup-token`, valid a year), when the business page was given one: the
# company's own, from its .env, handed to its `claude` processes on purpose (docs/business-home.md → The heart).
TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"


def clean_env(token: Optional[str] = None) -> Dict[str, str]:
    """Environment for a `claude` subprocess: no API key (so the subscription is used) and none of the variables a
    surrounding Claude Code session sets; only the company's own setup token when it has one."""
    env = {k: v for k, v in os.environ.items() if not (k.startswith("CLAUDE") or k.startswith("ANTHROPIC"))}
    if token:
        env[TOKEN_ENV] = token
    return env


def _workdir() -> str:
    d = Path(tempfile.gettempdir()) / "agentco-claude-code"      # empty on purpose: no project CLAUDE.md is picked up
    d.mkdir(exist_ok=True)
    return str(d)


def run_claude_code(prompt: str, system: str, model: str, schema: Optional[Dict[str, Any]] = None, effort: Optional[str] = None,
                    binary: Optional[str] = None, timeout: float = 600, stop_on: Optional[set] = None,
                    web: bool = False, content: Optional[List[Dict[str, Any]]] = None,
                    pictures: Optional[List[Dict[str, Any]]] = None, token: Optional[str] = None) -> Dict[str, Any]:
    """One isolated `claude -p` call: no built-in tools, no MCP servers, only local settings (no personal hooks or
    memory), nothing saved to session history. Reads Claude Code's live event stream: when the model calls one of the
    `stop_on` tools natively, that call is taken and the process stopped (Claude Code itself does not know those tools and
    would answer "No such tool available"). Returns the final result, or {"native_calls": [...], "text": ...}.
    `content`: the user's message as blocks (a picture and its text) instead of `prompt`; `pictures` (image blocks with
    their labels, from tool results): the prompt goes as one stream-json message with them."""
    exe = find_claude(binary)
    if not exe:
        raise ClaudeCodeError("Claude Code is not installed on this computer", "cc.missing")
    fd, sys_file = tempfile.mkstemp(suffix=".md")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(system)
    tools = ["--tools", "WebSearch", "WebFetch", "--allowedTools", "WebSearch", "WebFetch",
             "--disallowedTools", *[f"WebFetch(domain:{p}{d})" for d in NO_FETCH for p in ("", "*.")]] if web else ["--tools", ""]
    cmd = [exe, "-p", "--output-format", "stream-json", "--verbose", "--model", model, *tools, "--strict-mcp-config",
           "--setting-sources", "local", "--no-session-persistence", "--system-prompt-file", sys_file]
    if schema:
        cmd += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
    if effort:
        cmd += ["--effort", effort]
    if content or pictures:                                    # one stream-json message: its blocks, then the pictures
        cmd += ["--input-format", "stream-json"]
        parts: List[Dict[str, Any]] = list(content) if content else [{"type": "text", "text": prompt}]
        if pictures:
            parts += [{"type": "text", "text": "[Pictures from the tool results above, in order]"}, *pictures]
        prompt = json.dumps({"type": "user", "message": {"role": "user", "content": parts}}, ensure_ascii=False) + "\n"
    err = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, env=clean_env(token), cwd=_workdir())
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
        raise ClaudeCodeError(f"no answer within {int(timeout)} s" if timed_out.is_set() else detail or "no result from claude")
    err.close()
    if result.get("is_error"):
        text = str(result.get("result") or result.get("subtype") or "error")
        low = text.lower()
        rejected = result.get("api_error_status") == 401 or "failed to authenticate" in low   # e.g. a revoked token
        code = ("cc.login" if (rejected or "not logged in" in low or "/login" in low) else "cc.limit" if "limit" in low
                else "cc.error")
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
            results = [dict({"name": names.get(b.get("tool_use_id"), "?"), "result": _result_text(b.get("content"))},
                            **({"error": True} if b.get("is_error") else {}))
                       for b in content if b.get("type") == "tool_result"]
            texts = [b.get("text", "") for b in content if b.get("type") == "text"]
            if results:
                parts.append("[Tool results]\n" + json.dumps(results, ensure_ascii=False))
            if texts:
                parts.append("[Message]\n" + "\n".join(texts))
    parts.append("[Now]\nReply with one JSON object, as the rules above describe.")
    return "\n\n".join(parts)


MAX_RUN_PICTURES = 12        # a run's latest pictures go with each step (the first ones are dropped beyond it)


def _result_text(content: Any) -> Any:
    """A tool result as the transcript shows it: a result with pictures keeps its text and their labels (the pictures
    themselves go after the transcript, _pictures)."""
    if not isinstance(content, list):
        return content
    return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")


def _pictures(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The pictures of the run's tool results, each after its label, the latest MAX_RUN_PICTURES."""
    found: List[List[Dict[str, Any]]] = []
    for m in messages:
        for b in m["content"] if m["role"] == "user" and isinstance(m.get("content"), list) else []:
            parts = b.get("content") if isinstance(b, dict) and b.get("type") == "tool_result" else None
            for i, part in enumerate(parts if isinstance(parts, list) else []):
                if isinstance(part, dict) and part.get("type") == "image":
                    label = parts[i - 1] if i and isinstance(parts[i - 1], dict) and parts[i - 1].get("type") == "text" else None
                    found.append(([label] if label else []) + [part])
    return [block for pair in found[-MAX_RUN_PICTURES:] for block in pair]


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


class ClaudeCodeLLM:
    """Each model step runs through Claude Code (`claude -p`) signed in with the Claude subscription on this computer.

    For testing on your own machine only: a subscription is for its owner's own use, and its limits do not fit a whole
    company, so client installs use an API key. The engine keeps the loop, the per-agent tool allowlist, approvals and
    budgets exactly as with the API; Claude Code only decides the next step, in a fixed JSON shape, with its own tools off.
    """

    def __init__(self, binary: Optional[str] = None, timeout: float = 600, token: Optional[str] = None):
        self.binary, self.timeout, self.token = binary, timeout, token or None

    def read_image(self, model: str, tier: str, media_type: str, data: str, prompt: str) -> Dict[str, Any]:
        """What a picture says, as text, with Claude Code's own tools off like every step."""
        out = run_claude_code("", "You copy out documents.", TIER_ALIAS.get(tier, "sonnet"), None, EFFORT.get(tier), self.binary,
                              self.timeout, content=[{"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}},
                                                     {"type": "text", "text": prompt}], token=self.token)
        usage = {k: int((out.get("usage") or {}).get(k) or 0) for k in USAGE_KEYS}
        return {"text": str(out.get("result") or ""), "usage": usage, "model": model}

    def complete(self, model: str, tier: str, system: List[Dict[str, Any]], messages: List[Dict[str, Any]],
                 tools: List[Dict[str, Any]], web: bool = False) -> LLMReply:
        names = [t["name"] for t in tools]
        system_text = "\n\n".join(b.get("text", "") for b in system) + "\n\n" + _protocol(tools) + (WEB_PROTOCOL if web else "")
        pictures = _pictures(messages)                          # pictures tool results gave the model (Engine: `_images`)
        data = run_claude_code(_transcript(messages), system_text, TIER_ALIAS.get(tier, "sonnet"), _schema(names),
                               EFFORT.get(tier), self.binary, self.timeout, stop_on=set(names), web=web,
                               token=self.token, **({"pictures": pictures} if pictures else {}))
        if data.get("native_calls"):                            # the model called our tools the usual way
            out = {"answer": data.get("text") or "", "tool_calls": data["native_calls"]}
        else:
            out = data.get("structured_output")
            if not isinstance(out, dict):
                out = _json_from_text(str(data.get("result") or ""))
        blocks: List[Dict[str, Any]] = []
        answer = _clean_answer(str(out.get("answer") or ""))
        if answer:
            blocks.append({"type": "text", "text": answer})
        done = {(b["name"], json.dumps(b.get("input") or {}, sort_keys=True))                # calls already answered
                for m in messages if m["role"] == "assistant" and isinstance(m["content"], list)
                for b in m["content"] if b.get("type") == "tool_use"}
        calls = [c for c in (out.get("tool_calls") or []) if isinstance(c, dict) and c.get("name")
                 and (c["name"], json.dumps(c.get("input") or {}, sort_keys=True)) not in done]
        blocks += [{"type": "tool_use", "id": f"cc_{uuid.uuid4().hex[:12]}", "name": c["name"], "input": c.get("input") or {}} for c in calls]
        usage = {k: int((data.get("usage") or {}).get(k) or 0) for k in USAGE_KEYS}
        cited = "http" in answer
        sources = [] if cited or calls else (data.get("web_results") or [])[:8]   # only when the answer names no links itself
        return LLMReply(blocks or [{"type": "text", "text": ""}], "tool_use" if calls else "end_turn", usage, model, cost=0.0,
                        sources=sources, web_calls=data.get("web_calls") or [])


def provider_of(org: Dict[str, Any], env: Dict[str, str]) -> str:
    """'claude-code' (the Claude subscription) or 'anthropic' (an API key): the choice made on the business page
    (LLM_PROVIDER in the company's .env, apps/pages/services/connect.py) wins over company.yaml's llm.provider."""
    return env.get("LLM_PROVIDER") or (org.get("llm") or {}).get("provider") or "anthropic"


def make_llm(org: Dict[str, Any], env: Optional[Dict[str, str]] = None):
    """The model backend a company's org.json asks for (or the business page chose: LLM_PROVIDER)."""
    env = env if env is not None else dict(os.environ)
    llm = org.get("llm") or {}
    if provider_of(org, env) == "claude-code":
        return ClaudeCodeLLM(binary=env.get("CLAUDE_CODE_BIN"), token=env.get(TOKEN_ENV) or None)
    name = llm.get("api_key_env", "ANTHROPIC_API_KEY")
    key = env.get(name) if name in env else os.environ.get(name)   # an empty value in .env = disconnected on the page
    if not key:                                    # no key yet (setup skipped): runs, says so, the owner is told
        return NotConnectedLLM("claude.missing")
    return AnthropicLLM(api_key=key)


class NotConnectedLLM:
    """Stands in while no model backend can be built (no API key yet, setup skipped): the runtime still starts, the
    scheduler tells the owner (provider_watch) and every question fails with a code the bot and the page can name."""

    def __init__(self, code: str = "claude.missing", detail: str = ""):
        self.code, self.detail = code, detail

    def complete(self, *args: Any, **kwargs: Any) -> Any:
        raise ClaudeCodeError(self.detail or "no model provider is connected", self.code)


class LiveLLM:
    """The company's model backend, rebuilt when its .env changes: an API key added or the provider switched on the
    business page works from the next question, with no restart (docs/business-home.md → The heart). The file is
    looked at no more than every CHECK_SECONDS; its values win over the environment the runtime started with."""

    CHECK_SECONDS = 5.0

    def __init__(self, org: Dict[str, Any], env_path: Optional[Any] = None):
        self.org = org
        self.env_path = Path(env_path) if env_path else None
        self._stamp: Any = None
        self._checked = float("-inf")
        self._backend: Any = None
        self.backend()

    def _env(self) -> Dict[str, str]:
        env = dict(os.environ)
        if self.env_path is not None:
            from ..envfile import read_env
            env.update(read_env(self.env_path))
        return env

    def backend(self) -> Any:
        """The backend in force: rebuilt when the .env changed since it was made; NotConnectedLLM when it cannot be."""
        now = time.monotonic()
        if self._backend is not None and now - self._checked < self.CHECK_SECONDS:
            return self._backend
        self._checked = now
        try:
            stamp = self.env_path.stat().st_mtime_ns if self.env_path is not None else None
        except OSError:
            stamp = None
        if self._backend is None or stamp != self._stamp:
            self._stamp = stamp
            try:
                self._backend = make_llm(self.org, self._env())
            except Exception as exc:  # noqa: BLE001 — no key yet: the company runs, the owner is told
                self._backend = NotConnectedLLM("claude.missing", str(exc)[:160])
        return self._backend

    def complete(self, *args: Any, **kwargs: Any) -> Any:
        return self.backend().complete(*args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.backend(), name)
