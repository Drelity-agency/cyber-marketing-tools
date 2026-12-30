#!/usr/bin/env python3
"""kb: small local search over markdown notes.

Hybrid search (BM25 keywords + embeddings from Ollama), fused with
reciprocal rank fusion. Cites sources. No cloud calls.

Commands:
  kb index                 build or update the index (only changed notes are re-embedded)
  kb search "question"     show the best matching sections
  kb ask "question"        answer from the notes with a local model (Ollama)
  kb ask "q" --print       print the grounded prompt instead (paste into Claude)
  kb dump                  print every indexed note as one block (the "paste everything" test)
  kb eval questions.yaml   score retrieval: hit@5 and MRR for keyword, meaning and hybrid
  kb stats                 what is indexed

Settings live in kb.yaml next to this file. The index lives outside the workspace (~/.kb/).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("PyYAML missing. Run: pip install pyyaml")

HERE = Path(__file__).resolve().parent
VERSION = "0.2.0"

# ---------------------------------------------------------------- config

DEFAULTS = {
    "vault": str(HERE.parent / "example-workspace"),  # point this at your own notes
    "folders": ["market", "brand"],
    "skip": ["_templates", "README.md"],
    "ollama_url": "http://localhost:11434",
    "embed_model": "nomic-embed-text",
    "chat_model": "qwen3.6:35b-a3b",
    "num_ctx": 32768,
    "top_k": 6,
    "max_words": 350,
    "index_dir": "~/.kb",
    # Some embedding models want a prefix on queries and documents.
    "prefixes": {
        "nomic-embed-text": {"query": "search_query: ", "doc": "search_document: "},
        "qwen3-embedding": {
            "query": "Instruct: Given a question about a company's market, retrieve notes that answer it\nQuery: ",
            "doc": "",
        },
    },
}


def load_config(path: str | None) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    p = Path(path) if path else HERE / "kb.yaml"
    if p.exists():
        user = yaml.safe_load(p.read_text()) or {}
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    cfg["vault"] = str(Path(os.path.expanduser(cfg["vault"])).resolve())
    cfg["index_dir"] = os.path.expanduser(cfg["index_dir"])
    return cfg


def prefixes(cfg: dict, model: str) -> dict:
    for key, val in cfg["prefixes"].items():
        if model.startswith(key):
            return val
    return {"query": "", "doc": ""}


def index_path(cfg: dict, model: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", model)
    return Path(cfg["index_dir"]) / f"index-{safe}.json"


# ---------------------------------------------------------------- parsing

FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)
HEAD_RE = re.compile(r"^(#{1,4})\s+(.*)$")
STRIKE_RE = re.compile(r"~~.*?~~", re.S)


def parse_note(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    meta: dict = {}
    m = FM_RE.match(text)
    if m:
        try:
            meta = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError:
            meta = {}
        text = text[m.end():]
    return meta, text


def clean(text: str) -> str:
    # Superseded lines are struck through: leave them out of search.
    text = STRIKE_RE.sub("", text)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return text


def split_sections(body: str) -> list[tuple[str, str]]:
    """Split at headings. Returns (heading path, text)."""
    sections: list[tuple[str, str]] = []
    trail: list[str] = []
    buf: list[str] = []
    current = ""
    for line in body.splitlines():
        h = HEAD_RE.match(line)
        if h:
            if "".join(buf).strip():
                sections.append((current, "\n".join(buf).strip()))
            level = len(h.group(1))
            trail = trail[: level - 1] + [h.group(2).strip()]
            current = " > ".join(trail)
            buf = []
        else:
            buf.append(line)
    if "".join(buf).strip():
        sections.append((current, "\n".join(buf).strip()))
    return sections


def split_long(text: str, max_words: int) -> list[str]:
    words = text.split()
    if len(words) <= max_words:
        return [text]
    parts, cur, n = [], [], 0
    for para in re.split(r"\n\s*\n", text):
        w = len(para.split())
        if cur and n + w > max_words:
            parts.append("\n\n".join(cur))
            cur, n = [], 0
        cur.append(para)
        n += w
    if cur:
        parts.append("\n\n".join(cur))
    # A single huge paragraph (a long table): cut by lines.
    out = []
    for p in parts:
        if len(p.split()) <= max_words * 1.5:
            out.append(p)
            continue
        cur, n = [], 0
        for line in p.splitlines():
            w = len(line.split())
            if cur and n + w > max_words:
                out.append("\n".join(cur))
                cur, n = [], 0
            cur.append(line)
            n += w
        if cur:
            out.append("\n".join(cur))
    return out


def iter_notes(cfg: dict):
    vault = Path(cfg["vault"])
    for folder in cfg["folders"]:
        root = vault / folder
        if not root.exists():
            print(f"  (skipping missing folder: {folder})", file=sys.stderr)
            continue
        for p in sorted(root.rglob("*.md")):
            rel = p.relative_to(vault)
            if any(part in cfg["skip"] or part.startswith(".") for part in rel.parts):
                continue
            yield p, str(rel)


def make_chunks(cfg: dict, path: Path, rel: str) -> list[dict]:
    meta, body = parse_note(path)
    body = clean(body)
    title = str(meta.get("name") or path.stem)
    desc = str(meta.get("description") or "")
    tags = meta.get("tags") or []
    if isinstance(tags, str):
        tags = [tags]
    ntype = str(meta.get("type") or "")
    chunks = []
    for heading, text in split_sections(body):
        for i, part in enumerate(split_long(text, cfg["max_words"])):
            # Context header: a cheap version of Anthropic's "contextual
            # retrieval". Every chunk says which note and section it is from.
            header = f"Note: {title}. {desc}\nSection: {heading or '(top)'}"
            chunks.append({
                "id": f"{rel}#{heading}#{i}",
                "path": rel,
                "heading": heading,
                "title": title,
                "type": ntype,
                "tags": [str(t) for t in tags],
                "updated": str(meta.get("updated") or ""),
                "text": part,
                "embed_text": f"{header}\n\n{part}",
            })
    return chunks


# ---------------------------------------------------------------- ollama

def ollama(cfg: dict, endpoint: str, payload: dict, timeout: int = 600) -> dict:
    url = cfg["ollama_url"].rstrip("/") + endpoint
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:300]
        model = payload.get("model", "")
        if e.code == 404:
            sys.exit(f"Ollama is running but says: {body or 'not found'}\n"
                     f"Check the model is installed: ollama list\nIf it's missing: ollama pull {model}")
        sys.exit(f"Ollama error {e.code}: {body}")
    except urllib.error.URLError as e:
        sys.exit(f"Can't reach Ollama at {cfg['ollama_url']} ({e}). Start it with: ollama serve")


def embed(cfg: dict, model: str, texts: list[str], batch: int = 16) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), batch):
        res = ollama(cfg, "/api/embed", {"model": model, "input": texts[i:i + batch]})
        if "embeddings" not in res:
            sys.exit(f"Embedding failed: {res}. Is the model pulled? ollama pull {model}")
        out.extend(res["embeddings"])
    return out


def norm(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


# ---------------------------------------------------------------- index

def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def cmd_index(cfg: dict, model: str, quiet: bool = False) -> dict:
    ip = index_path(cfg, model)
    old = json.loads(ip.read_text()) if ip.exists() else {"files": {}, "chunks": []}
    old_by_path: dict[str, list[dict]] = {}
    for c in old["chunks"]:
        old_by_path.setdefault(c["path"], []).append(c)

    pre = prefixes(cfg, model)["doc"]
    files, chunks, to_embed = {}, [], []
    changed = 0
    for path, rel in iter_notes(cfg):
        h = file_hash(path)
        files[rel] = h
        if old["files"].get(rel) == h and rel in old_by_path:
            chunks.extend(old_by_path[rel])
            continue
        changed += 1
        for c in make_chunks(cfg, path, rel):
            chunks.append(c)
            to_embed.append(c)

    if to_embed:
        t0 = time.time()
        vecs = embed(cfg, model, [pre + c["embed_text"] for c in to_embed])
        for c, v in zip(to_embed, vecs):
            c["vec"] = [round(x, 5) for x in norm(v)]
        if not quiet:
            print(f"Embedded {len(to_embed)} sections from {changed} changed notes "
                  f"in {time.time() - t0:.1f}s with {model}")
    removed = set(old["files"]) - set(files)
    ip.parent.mkdir(parents=True, exist_ok=True)
    data = {"version": VERSION, "model": model, "vault": cfg["vault"],
            "built": time.strftime("%Y-%m-%d %H:%M"), "files": files, "chunks": chunks}
    ip.write_text(json.dumps(data))
    if not quiet:
        print(f"Index: {len(files)} notes, {len(chunks)} sections"
              + (f", {len(removed)} removed" if removed else "") + f" -> {ip}")
    return data


def load_index(cfg: dict, model: str) -> dict:
    # Always refresh first, so search never runs on stale notes.
    return cmd_index(cfg, model, quiet=True)


# ---------------------------------------------------------------- search

TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> list[str]:
    toks = TOKEN_RE.findall(text.lower())
    # Join letter+number pairs so "NIS 2" and "NIS2" match.
    joined = [a + b for a, b in zip(toks, toks[1:]) if a.isalpha() and b.isdigit()]
    return toks + joined


def bm25_rank(chunks: list[dict], query: str, k1: float = 1.5, b: float = 0.75) -> list[tuple[int, float]]:
    docs = [tokens(c["embed_text"]) for c in chunks]
    if not docs:
        return []
    avg = sum(len(d) for d in docs) / len(docs)
    df = Counter()
    for d in docs:
        df.update(set(d))
    n = len(docs)
    q = tokens(query)
    scores = []
    for i, d in enumerate(docs):
        tf = Counter(d)
        s = 0.0
        for t in q:
            if t not in tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        if s > 0:
            scores.append((i, s))
    return sorted(scores, key=lambda x: -x[1])


def vec_rank(cfg: dict, model: str, chunks: list[dict], query: str) -> list[tuple[int, float]]:
    qv = norm(embed(cfg, model, [prefixes(cfg, model)["query"] + query])[0])
    scores = [(i, sum(a * b for a, b in zip(qv, c["vec"]))) for i, c in enumerate(chunks)]
    return sorted(scores, key=lambda x: -x[1])


def rrf(*rankings: list[tuple[int, float]], k: int = 60) -> list[tuple[int, float]]:
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, (i, _) in enumerate(ranking):
            fused[i] = fused.get(i, 0.0) + 1.0 / (k + rank + 1)
    return sorted(fused.items(), key=lambda x: -x[1])


def search(cfg: dict, model: str, data: dict, query: str, mode: str = "hybrid",
           ntype: str | None = None, tag: str | None = None) -> list[tuple[dict, float]]:
    chunks = data["chunks"]
    idx = [i for i, c in enumerate(chunks)
           if (not ntype or c["type"] == ntype) and (not tag or tag in c["tags"])]
    sub = [chunks[i] for i in idx]
    if mode == "keyword":
        ranked = bm25_rank(sub, query)
    elif mode == "meaning":
        ranked = vec_rank(cfg, model, sub, query)
    else:
        ranked = rrf(bm25_rank(sub, query), vec_rank(cfg, model, sub, query))
    return [(sub[i], s) for i, s in ranked]


def cmd_search(cfg, model, args):
    data = load_index(cfg, model)
    res = search(cfg, model, data, args.query, args.mode, args.type, args.tag)[: args.k]
    if not res:
        print("No matches.")
        return
    for n, (c, s) in enumerate(res, 1):
        snippet = " ".join(c["text"].split())[:220]
        print(f"[{n}] {c['path']} > {c['heading'] or '(top)'}   ({s:.3f})")
        print(f"    {snippet}\n")


# ---------------------------------------------------------------- ask

ASK_RULES = """You answer questions about Drelity's market using ONLY the numbered sources below.
Rules:
1. Every sentence that states a fact ends with its source number, like [2]. No source, no sentence.
2. If the sources don't answer the question, say "The notes don't cover this" and name what is missing. Do not fill gaps from memory.
3. Respect the claim labels you see. [VERIFIED] and [EXPERIENCE] lines can be stated plainly. [OPINION] and [POSITION] lines must be framed as a view ("in Drelity's view", "Maria's position is"), never as fact. [UNVERIFIED] lines must be reported as unverified, never as true.
4. Prefer sections that answer the question directly. Ignore sources that are off topic rather than forcing them in.
5. If two sources disagree, say so and give both, with their dates.
6. UK spelling. Plain sentences. No hype. Short.
"""


def build_prompt(results: list[tuple[dict, float]], question: str) -> str:
    blocks = []
    for n, (c, _) in enumerate(results, 1):
        when = f", updated {c['updated']}" if c["updated"] else ""
        blocks.append(f"[{n}] {c['path']} > {c['heading'] or '(top)'}{when}\n{c['text']}")
    return f"{ASK_RULES}\nSOURCES\n\n" + "\n\n---\n\n".join(blocks) + f"\n\nQUESTION\n{question}\n"


def all_notes_as_results(cfg) -> list[tuple[dict, float]]:
    """The paste-everything mode: every note, whole, as one source each."""
    out = []
    for path, rel in iter_notes(cfg):
        meta, body = parse_note(path)
        out.append(({"path": rel, "heading": "", "updated": str(meta.get("updated") or ""),
                     "text": clean(body).strip()}, 0.0))
    return out


def cmd_ask(cfg, model, args):
    if args.all:
        res = all_notes_as_results(cfg)
        words = sum(len(c["text"].split()) for c, _ in res)
        print(f"(paste-everything: {len(res)} notes, ~{int(words * 1.35)} tokens)", file=sys.stderr)
        cfg["num_ctx"] = max(cfg["num_ctx"], int(words * 1.35) + 4096)
    else:
        data = load_index(cfg, model)
        res = search(cfg, model, data, args.query, "hybrid", args.type, args.tag)[: args.k]
    prompt = build_prompt(res, args.query)
    if args.print:
        print(prompt)
        return
    t0 = time.time()
    out = ollama(cfg, "/api/chat", {
        "model": args.chat_model or cfg["chat_model"],
        "messages": [{"role": "user", "content": prompt}],
        "stream": False, "think": False,
        "options": {"num_ctx": cfg["num_ctx"], "temperature": 0.2},
    })
    print(out["message"]["content"].strip())
    print("\nSources:")
    for n, (c, _) in enumerate(res, 1):
        print(f"  [{n}] {c['path']} > {c['heading'] or '(top)'}")
    print(f"({time.time() - t0:.0f}s)")


# ---------------------------------------------------------------- dump / stats

def cmd_dump(cfg, args):
    out = []
    for path, rel in iter_notes(cfg):
        meta, body = parse_note(path)
        out.append(f"=== {rel} ===\n{clean(body).strip()}")
    text = "\n\n".join(out)
    words = len(text.split())
    print(text)
    print(f"\n[{len(out)} notes, ~{words} words, ~{int(words * 1.35)} tokens]", file=sys.stderr)


def cmd_stats(cfg, model):
    data = load_index(cfg, model)
    by_type = Counter(c["type"] or "(none)" for c in data["chunks"])
    words = sum(len(c["text"].split()) for c in data["chunks"])
    print(f"Model: {model}\nVault: {cfg['vault']}\nFolders: {', '.join(cfg['folders'])}")
    print(f"Notes: {len(data['files'])}  Sections: {len(data['chunks'])}  "
          f"~{words} words (~{int(words * 1.35)} tokens)")
    for t, n in by_type.most_common():
        print(f"  {t}: {n} sections")


# ---------------------------------------------------------------- eval

def cmd_eval(cfg, model, args):
    """questions.yaml: list of {q: question, expect: [path or path fragment, ...]}"""
    qs = yaml.safe_load(Path(args.file).read_text())
    data = load_index(cfg, model)
    modes = ["keyword", "meaning", "hybrid"]
    tot = {m: {"hit": 0, "rr": 0.0} for m in modes}
    rows = []
    for item in qs:
        q, expect = item["q"], [e.lower() for e in item["expect"]]
        row = [q[:60]]
        for m in modes:
            res = search(cfg, model, data, q, m)[:5]
            rank = next((r for r, (c, _) in enumerate(res, 1)
                         if any(e in (c["path"] + "#" + c["heading"]).lower() for e in expect)), None)
            if rank:
                tot[m]["hit"] += 1
                tot[m]["rr"] += 1 / rank
            row.append(str(rank or "-"))
        rows.append(row)
    print(f"Retrieval eval with {model}: rank of first correct note in top 5 ('-' = missed)\n")
    print(f"{'question':62} keyword meaning hybrid")
    for r in rows:
        print(f"{r[0]:62} {r[1]:>7} {r[2]:>7} {r[3]:>6}")
    n = len(qs)
    print()
    for m in modes:
        print(f"{m:8} hit@5 {tot[m]['hit']}/{n} ({100 * tot[m]['hit'] / n:.0f}%)   MRR {tot[m]['rr'] / n:.2f}")


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(prog="kb", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config")
    ap.add_argument("--embed-model", help="override embed_model from kb.yaml")
    ap.add_argument("--folder", action="append", dest="folders",
                    help="use only this folder (repeat for more), e.g. --folder \"market\"")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("index")
    sub.add_parser("stats")
    sub.add_parser("dump")
    for name in ("search", "ask"):
        p = sub.add_parser(name)
        p.add_argument("query")
        p.add_argument("-k", type=int, default=None)
        p.add_argument("--type", help="only notes of this type (competitor, segment, regulation...)")
        p.add_argument("--tag")
        if name == "search":
            p.add_argument("--mode", choices=["hybrid", "keyword", "meaning"], default="hybrid")
        else:
            p.add_argument("--print", action="store_true", help="print the prompt instead of calling Ollama")
            p.add_argument("--chat-model")
            p.add_argument("--all", action="store_true",
                           help="skip search: give the model every note whole (paste-everything test)")
    p = sub.add_parser("eval")
    p.add_argument("file")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    if args.folders:
        cfg["folders"] = args.folders
    model = args.embed_model or cfg["embed_model"]
    if getattr(args, "k", None) is None and hasattr(args, "k"):
        args.k = cfg["top_k"]
    if args.cmd == "index":
        cmd_index(cfg, model)
    elif args.cmd == "stats":
        cmd_stats(cfg, model)
    elif args.cmd == "dump":
        cmd_dump(cfg, args)
    elif args.cmd == "search":
        cmd_search(cfg, model, args)
    elif args.cmd == "ask":
        cmd_ask(cfg, model, args)
    elif args.cmd == "eval":
        cmd_eval(cfg, model, args)


if __name__ == "__main__":
    main()
