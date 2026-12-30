"""kb-mcp: my market notes as an MCP server, read-only.

Wraps kb.py so any MCP client (Claude Desktop, Claude Code, Hermes)
can search the notes. Read-only. Only the folders in kb.yaml are served, and
that limit is enforced here in code, not left to the prompt.

Run by the client, not by hand:
    python3 kb_mcp.py
Test by hand:
    python3 kb_mcp.py --selftest "who do prospects compare Drelity with"
"""
from __future__ import annotations

import contextlib
import importlib.util
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Override with KB_PATH if kb.py moves.
KB_PATH = Path(os.environ.get("KB_PATH", HERE / "kb.py"))

spec = importlib.util.spec_from_file_location("kb", KB_PATH)
kb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb)

CFG = kb.load_config(os.environ.get("KB_CONFIG"))
MODEL = CFG["embed_model"]
WORKSPACE = Path(CFG["vault"]).expanduser().resolve()
ALLOWED = [(WORKSPACE / f).resolve() for f in CFG["folders"]]
MAX_K = 10
MAX_NOTE_CHARS = 20000


def quiet():
    # MCP over stdio uses stdout for the protocol. kb.py prints progress,
    # so send anything it prints to stderr instead.
    return contextlib.redirect_stdout(sys.stderr)


def do_search(question: str, note_type: str | None = None, k: int = 6) -> str:
    k = max(1, min(int(k), MAX_K))
    with quiet():
        data = kb.load_index(CFG, MODEL)
        res = kb.search(CFG, MODEL, data, question, "hybrid", note_type or None, None)[:k]
    if not res:
        return "No matching sections. The notes may not cover this."
    out = [f"Top {len(res)} sections from Maria's notes for: {question}\n"
           "Keep claim labels as written (VERIFIED, EXPERIENCE, OPINION, POSITION, UNVERIFIED). "
           "Cite the path for every fact.\n"]
    for n, (c, s) in enumerate(res, 1):
        when = f" | updated {c['updated']}" if c.get("updated") else ""
        out.append(f"[{n}] {c['path']} > {c['heading'] or '(top)'}{when}\n{c['text'].strip()}")
    return "\n\n---\n\n".join(out)


def do_read(path: str) -> str:
    p = (WORKSPACE / path).resolve()
    if not any(p == a or a in p.parents for a in ALLOWED):
        return f"Refused: {path} is outside the folders this server serves ({', '.join(CFG['folders'])})."
    if p.suffix != ".md" or not p.is_file():
        return f"Not found: {path}"
    text = p.read_text(encoding="utf-8")
    if len(text) > MAX_NOTE_CHARS:
        text = text[:MAX_NOTE_CHARS] + "\n\n[cut: note longer than 20,000 characters]"
    return text


def build_server():
    from mcp.server.mcpserver import MCPServer  # mcp >= 2.0
    from mcp.types import ToolAnnotations

    server = MCPServer(
        name="kb",
        version="0.1.0",
        instructions=("Search Maria's own notes on Drelity's market, competitors, segments, "
                      "regulations and brand. Use before writing any competitive, segment or "
                      "compliance claim. Answer only from what the tools return."),
    )
    ro = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

    @server.tool(annotations=ro)
    def kb_search(question: str, note_type: str = "", k: int = 6) -> str:
        """Hybrid (keyword + meaning) search over the market notes.
        note_type: optional, one of competitor, segment, regulation, buying, battlecard.
        Returns the best-matching sections with their note paths."""
        return do_search(question, note_type, k)

    @server.tool(annotations=ro)
    def kb_read_note(path: str) -> str:
        """Read one whole note by the path kb_search returned, e.g. 'market/regulations/nis2.md'."""
        return do_read(path)

    return server


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        q = " ".join(sys.argv[2:]) or "who do prospects compare Drelity with"
        print(do_search(q, k=3))
        print("\n=== outside-folder check ===")
        print(do_read("../../../etc/passwd"))
        print(do_read("logs/activity-log.md"))
    else:
        build_server().run("stdio")
