"""A client folder's Claude Code hook (.claude/guard.py, PreToolUse, written by `agentco new`).

From a client's folder Claude changes that client's things only, never the platform: an Agentic checkout, known by
its agentco/ and marketplace/. Marketplace work is done with Claude opened in the Agentic folder; a change the core
needs is an issue for the platform team. Standard library only: it runs with any python3.
"""
import json
import sys
from pathlib import Path

CLIENT = Path(__file__).resolve().parent.parent          # this file lives in <client folder>/.claude/


def platform_root(path):
    for d in (path, *path.parents):
        if (d / "agentco" / "__init__.py").is_file() and (d / "marketplace").is_dir():
            return d
    return None


def refusal(event, client=CLIENT):
    """Why this tool call may not run, or None."""
    inp = event.get("tool_input") or {}
    target = inp.get("file_path") or inp.get("notebook_path")
    if not target:
        return None
    path = Path(target).resolve()
    if path == client or client in path.parents:
        return None                                         # this client's own folder: theirs
    root = platform_root(path.parent)
    if root is None:
        return None
    return ("%s is in the platform (%s): it is never changed from a client's folder. A connector for a product, an "
            "agent or a package every client would want: open Claude in the Agentic folder and send a pull request "
            "(docs/recipes.md there). A change the core needs: an issue for the platform team. Do not work around "
            "this." % (target, root))


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    why = refusal(event)
    if why:
        print(why, file=sys.stderr)
        return 2                                            # Claude Code: block the call, tell the model why
    return 0


if __name__ == "__main__":
    sys.exit(main())
