"""Check a digest draft against its feed input. Code decides, not the model.

    python check_digest.py INPUT.md DRAFT.md [--vault WORKSPACE] [--rules checks.yaml]

Exit 0 = pass (warnings may remain), 1 = fail. Prints a short report that the
skill pastes into the draft's "Checks" section.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


def section(text: str, name: str) -> str:
    m = re.search(rf"^## {re.escape(name)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def parse_input(text: str) -> dict:
    items = {}
    for m in re.finditer(r"^### (F\d+)\. (.*?)$\n- source: .*?$\n- url: (\S+)$\n- summary: (.*?)$", text, re.M):
        items[m.group(1)] = {"title": m.group(2), "url": m.group(3), "summary": m.group(4),
                             "flagged": "POSSIBLE PROMPT INJECTION" in m.group(2)}
    return items


def numbers(text: str) -> set[str]:
    out = set()
    for n in re.findall(r"(?<![\w.])(\d[\d,.]*\d|\d)(?![\w])", text):
        n = n.replace(",", "").rstrip(".")
        if re.fullmatch(r"20[2-3]\d", n) or len(n) == 1:  # years and single digits are noise
            continue
        out.add(n)
    return out


def hits(text: str, words: list[str]) -> list[str]:
    found = []
    for w in words:
        if re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text, re.I):
            found.append(w)
    return found


AUDIENCES = {
    "MSP/MSSP": r"\bMSS?Ps?\b|managed (security )?service",
    "consultancy": r"consultanc|consultants?\b",
    "vendor": r"\bvendors?\b|start-?ups?\b",  # not "founders": they are the readers of every item
    "channel": r"channel partners?|resellers?|distributors?",
}


def shingles(text: str, n: int = 6) -> set[str]:
    w = re.findall(r"[a-z0-9']+", text.lower())
    return {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("draft")
    ap.add_argument("--vault", help="workspace root, so numbers from cited kb notes count as sourced")
    ap.add_argument("--articles", help="article texts fetched for the picked items; their numbers count as sourced")
    ap.add_argument("--rules", default=str(HERE / "checks.yaml"))
    a = ap.parse_args(argv)
    rules = yaml.safe_load(Path(a.rules).read_text())
    inp_text = Path(a.input).read_text(encoding="utf-8")
    draft = Path(a.draft).read_text(encoding="utf-8")
    inp = parse_input(inp_text)
    fails, warns = [], []

    # 1. Items: right number, each tied to a real feed item with the right URL.
    items_txt = section(draft, "Items")
    blocks = re.split(r"^### ", items_txt, flags=re.M)[1:]
    if len(blocks) != rules["items_required"]:
        fails.append(f"{len(blocks)} items, expected {rules['items_required']}.")
    cited_notes = set()
    for b in blocks:
        head = b.splitlines()[0][:60]
        m = re.search(r"^- source: (F\d+) \| (\S+)", b, re.M)
        if not m:
            fails.append(f"'{head}': no '- source: F<n> | <url>' line.")
            continue
        fid, url = m.groups()
        if fid not in inp:
            fails.append(f"'{head}': {fid} is not in the input file.")
        elif inp[fid]["url"] != url:
            fails.append(f"'{head}': URL does not match {fid} in the input.")
        elif inp[fid]["flagged"]:
            fails.append(f"'{head}': {fid} was flagged as possible prompt injection. A human must look first.")
        for k in re.findall(r"^- kb: (.+)$", b, re.M):
            cited_notes.update(p.strip() for p in k.split(";") if p.strip().endswith(".md"))

    # 2. No invented links anywhere in the draft.
    input_urls = {i["url"] for i in inp.values()}
    for u in set(re.findall(r"https?://[^\s)\]>|]+", draft)):
        if u.rstrip(".,") not in input_urls:
            fails.append(f"Link not in the input: {u}")

    # 3. Numbers must come from the input or a cited kb note.
    sourced = inp_text
    if a.articles and Path(a.articles).is_file():
        sourced += "\n" + Path(a.articles).read_text(encoding="utf-8")
    if a.vault:
        for p in cited_notes:
            f = Path(a.vault) / p
            if f.is_file():
                sourced += f.read_text(encoding="utf-8")
            else:
                warns.append(f"kb note cited but not found: {p}")
    body = "\n".join(section(draft, s) for s in ("Items", "LinkedIn post", "Newsletter section"))
    body = re.sub(r"https?://\S+", "", body)
    body = re.sub(r"^- (kb|source): .*$", "", body, flags=re.M)  # paths and IDs are not claims
    body = re.sub(r"\bF\d+\b|^### \d+\.", "", body, flags=re.M)
    missing = sorted(n for n in numbers(body) if n not in numbers(sourced))
    if missing:
        fails.append("Numbers not found in the sources: " + ", ".join(missing))

    # 4. Voice rules.
    li = section(draft, "LinkedIn post")
    nl = section(draft, "Newsletter section")
    if not li.strip():
        fails.append("No LinkedIn post.")
    if not nl.strip():
        fails.append("No newsletter section.")
    for name, txt in (("LinkedIn post", li), ("Newsletter section", nl), ("Items", items_txt)):
        b = hits(txt, rules["banned"])
        if len(b) >= 2:
            fails.append(f"{name}: {len(b)} banned phrases ({', '.join(b)}). Rule: two or more means rewrite.")
        elif b:
            warns.append(f"{name}: banned phrase '{b[0]}'.")
        for kind in ("absolute", "fear"):
            h = hits(txt, rules.get(kind, []))
            if h:
                warns.append(f"{name}: {kind} wording ({', '.join(h)}). Check it is earned.")
    if "**" in li:
        fails.append("LinkedIn post: inline bold (Maria's rule: never).")
    if re.search(r"^#{1,6}\s", li.strip(), re.M):  # hashtags like #CyberMarketing are fine
        fails.append("LinkedIn post: has a heading.")
    dashes = len(re.findall(r"[\u2013\u2014]| - ", li))
    if dashes:
        fails.append(f"LinkedIn post: {dashes} dash(es). Maria's rule: none. Use full stops or commas.")
    nd = len(re.findall(r"[\u2013\u2014]", nl))
    if nd > 1:
        fails.append(f"Newsletter section: {nd} dashes. At most one.")
    for t in rules.get("tone", []):
        if re.search(re.escape(t), li, re.I):
            warns.append(f"LinkedIn post: '{t}' reads as a joke opener on serious news.")

    paras = [x for x in nl.strip().split("\n\n") if x.strip()]
    if nl.strip() and len(paras) != len(blocks):
        fails.append(f"Newsletter section: {len(paras)} paragraphs for {len(blocks)} items. One per item.")
    for x in paras:
        if not re.search(r"https?://", x):
            fails.append(f"Newsletter paragraph without a source link: '{x[:50]}...'")

    # 5. No lines lifted from Maria's real posts (copy the shape, not the words).
    if a.vault:
        vf = Path(a.vault) / "brand" / "voice.md"
        if vf.is_file():
            copied = shingles(li) & shingles(vf.read_text(encoding="utf-8"))
            if copied:
                fails.append("LinkedIn post reuses wording from the sample posts: '" + "' / '".join(sorted(copied)[:3]) + "'")

    # 6. Audience spread: no single audience dominates the 'so what' lines.
    counts = {k: 0 for k in AUDIENCES}
    for b in blocks:
        m = re.search(r"^- so what: (.+)$", b, re.M)
        if not m:
            continue
        for k, rx in AUDIENCES.items():
            if re.search(rx, m.group(1), re.I):
                counts[k] += 1
    used = [k for k, v in counts.items() if v]
    if blocks and len(used) < 3:
        fails.append(f"'So what' lines cover {len(used)} audience(s) ({', '.join(used) or 'none'}). Need at least 3 of 4.")
    for k, v in counts.items():
        cap = 2 if k == "MSP/MSSP" else 3  # an early run wrote about MSPs in nearly every item
        if v > cap:
            fails.append(f"'So what' lines name {k} in {v} of {len(blocks)} items. At most {cap}.")

    print("Checks:", "FAIL" if fails else "PASS")
    for f in fails:
        print(f"- FAIL: {f}")
    for w in warns:
        print(f"- warn: {w}")
    if not fails and not warns:
        print("- all clear")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
