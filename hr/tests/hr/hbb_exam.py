"""The H.B.B exam against a real model, on a LOCAL stand (never a client's server): every case of hbb_exam.yaml is
asked through CompanyAPI.ask(route=True) — the same door a Telegram message takes, the router included — in its own
private chat as the owner, and graded: who answered, which tools ran, words the answer must not say, the entity named.

    COMPANY_DIR=<local company folder> python tests/hr/hbb_exam.py [--only 1,13,51] [--json out.json]

It refuses a company whose DATABASE_URL is not on this machine (localhost / 127.0.0.1 / a socket), because it adds the
exam's invented records (tests/hr/test_hbb_exam.build_world) to that database. Approvals it causes stay pending: it
never decides one. Costs model calls (about 54 questions + the router)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
EXAM = ROOT / "tests/hr/hbb_exam.yaml"


def local_only(url: str) -> None:
    host = urlparse(url).hostname or ""
    if host not in ("", "localhost", "127.0.0.1", "::1"):
        raise SystemExit(f"refused: the company's database is on «{host}», not this machine — the exam runs on a local stand")


def short(name: str) -> str:
    return name.split("__", 1)[-1].split(":", 1)[-1]


def grade(case: Dict[str, Any], turn: Any, refs: Dict[str, str], tools: List[str], args: List[Dict[str, Any]]) -> List[str]:
    want, bad = case["expect"], []
    if turn.agent != want["agent"]:
        bad.append(f"agent {turn.agent} ≠ {want['agent']}")
    if want.get("tools") and not set(want["tools"]) & set(tools):
        bad.append(f"tools {tools} ∌ any of {want['tools']}")
    for word in want.get("never") or []:
        if word.lower() in (turn.text or "").lower():
            bad.append(f"said «{word}»")
    for key, value in (want.get("args") or {}).items():
        if not any(str(a.get(key)).lower() == str(value).lower() for a in args):
            bad.append(f"no call with {key}={value}")
    ent = want.get("entity")
    if ent and ent in refs and refs[ent].startswith("K-") and refs[ent] not in (turn.text or "") \
            and not any(refs[ent] in json.dumps(a, ensure_ascii=False) for a in args):
        bad.append(f"{refs[ent]} not named")                       # a candidate: the answer or a call names its K-number
    return bad


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--only", default="")
    p.add_argument("--json", default="")
    a = p.parse_args()
    company = Path(os.environ.get("COMPANY_DIR") or "").resolve()
    if not (company / "company.yaml").exists():
        raise SystemExit("COMPANY_DIR must name a local company folder (company.yaml)")
    import yaml

    from hrapp.service import company_store, ensure_build, runtime_env
    env = runtime_env(company)
    local_only(env.get("DATABASE_URL", ""))
    os.environ.setdefault("HRAPP_ROUTING", "on")
    from hrapp.runtime.api import CompanyAPI
    from hrapp.runtime.conversations import ChatRef, SenderRef
    from hrapp.runtime.engine import Engine
    from hrapp.runtime.llm import make_llm
    from hrapp.runtime.packages import search_path
    org_path = ensure_build(company)
    org = json.loads(org_path.read_text(encoding="utf-8"))
    store = company_store(company)
    engine = Engine(org, make_llm(org, env), store, packages_path=search_path(org_path), company_dir=company)
    api = CompanyAPI(engine, company, org["channels"].get("owner_chat"))
    exam = yaml.safe_load(EXAM.read_text(encoding="utf-8"))
    from tests.hr.test_hbb_exam import build_world, said
    with store.using():
        refs = build_world(exam["world"])
    owner = next((x for x in api.people.values() if x.get("owner")), None) if hasattr(api, "people") else None
    owner = owner or {"name": "Exam owner", "owner": True, "telegram_id": 990000001}
    calls: List[Dict[str, Any]] = []
    engine.hub.subscribe("tool_call", lambda **e: calls.append(e), owner="exam")
    only = {int(x) for x in a.only.split(",") if x.strip()}
    results = []
    for case in exam["cases"]:
        if only and case["id"] not in only:
            continue
        chat = ChatRef(front="main", external_id=f"exam-{case['id']}-{int(time.time())}", kind="private")
        sender = SenderRef(channel="telegram", external_id=str(owner.get("telegram_id")), display_name=owner["name"],
                           member_name=owner["name"])
        started = time.time()
        for text in case["say"]:
            calls.clear()
            turn = api.ask("main", said(text, refs), person=owner, chat=chat, sender=sender, route=True)
        tools = [short(c.get("name", "")) for c in calls]
        args = [c.get("input") or {} for c in calls]
        bad = grade(case, turn, refs, tools, args)
        results.append({"id": case["id"], "ok": not bad, "why": bad, "agent": turn.agent, "tools": tools,
                        "seconds": round(time.time() - started, 1), "answer": (turn.text or "")[:400]})
        print(f"{'OK ' if not bad else 'BAD'} #{case['id']:>2} {turn.agent:<14} {', '.join(tools)[:60]:<60} {'; '.join(bad)}",
              flush=True)
    ok = sum(r["ok"] for r in results)
    print(f"\n{ok}/{len(results)} passed")
    if a.json:
        Path(a.json).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
