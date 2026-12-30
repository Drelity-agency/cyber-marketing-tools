#!/usr/bin/env python3
"""Anonymiser v0.2.

Replaces sensitive details with placeholders before text leaves the Mac,
and swaps them back afterwards.

  anon.py anonymise FILE [--show]            writes FILE.anon.md, saves the mapping outside the workspace
                                             FILE can be .md, .txt or a text-based PDF. Qwen pass is on by default.
  anon.py restore FILE [--job JOB_ID]        swaps placeholders back (latest job if --job is left out)
  anon.py test [--qwen]                      runs the test set and counts what slipped through

Mappings live in ~/.anonymiser/mappings/ and never go in the workspace.
"""
import argparse
import datetime as dt
import io
import json
import re
import sys
import urllib.request
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
HOME_DIR = Path.home() / ".anonymiser"
MAP_DIR = HOME_DIR / "mappings"
DEBUG = False
PLACEHOLDER_RE = re.compile(r"\[([A-Z]+)_(\d+)\]")


# ---------- config ----------

def load_config(test=False):
    cfg = yaml.safe_load((HERE / "rules.yaml").read_text())
    known = {}
    paths = [HERE / "tests" / "known_entities_test.yaml"] if test else [HOME_DIR / "known_entities.yaml"]
    for path in paths:
        if path.exists():
            data = yaml.safe_load(path.read_text()) or {}
            for etype, names in data.items():
                known.setdefault(etype, []).extend(n for n in (names or []) if n)
    cfg["known"] = known
    cfg["allow_lower"] = {a.lower() for a in cfg.get("allow_list", [])}
    return cfg


# ---------- reading input safely ----------

MIN_CHARS_PER_PAGE = 40


class InputRefused(Exception):
    """The file can't be anonymised safely. Nothing is written."""


def read_input(src):
    """Return the text of a .md/.txt file or a text-based PDF. Refuse anything else."""
    if not src.exists():
        raise InputRefused(f"File not found: {src}")
    data = src.read_bytes()
    if data[:5] == b"%PDF-" or src.suffix.lower() == ".pdf":
        return read_pdf(data)
    if b"\x00" in data[:8192]:
        raise InputRefused("This is a binary file, not text. Supported: .md, .txt and text-based PDFs. "
                           "For Word files, save as PDF or copy the text into a .md file.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise InputRefused("This file isn't UTF-8 text, so it may be binary or a different encoding. "
                           "Copy the text into a new .md file and try again.") from None
    control = sum(1 for c in text if ord(c) < 32 and c not in "\n\r\t\f")
    if text and control / len(text) > 0.01:
        raise InputRefused("This file contains binary data, not readable text.")
    return text


def read_pdf(data):
    try:
        from pypdf import PdfReader
        from pypdf.errors import DependencyError, PdfReadError
    except ImportError:
        raise InputRefused("PDF support needs pypdf. Install it once with:\n"
                           "  pip install pypdf cryptography") from None
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                unlocked = reader.decrypt("")  # many signed PDFs are encrypted with no open password
            except DependencyError:
                raise InputRefused("This PDF is encrypted and opening it needs the 'cryptography' package:\n"
                                   "  pip install cryptography") from None
            if not unlocked:
                raise InputRefused("This PDF needs a password to open. The anonymiser never asks for or "
                                   "stores passwords. Open it yourself, export an unlocked copy, and run that.")
        pages = [(page.extract_text() or "") for page in reader.pages]
    except InputRefused:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as e:
        raise InputRefused(f"This PDF couldn't be read ({type(e).__name__}). It may be damaged.") from None
    readable = len(re.sub(r"\s", "", "".join(pages)))
    if not pages or readable < MIN_CHARS_PER_PAGE * len(pages):
        raise InputRefused(f"This PDF has almost no readable text ({readable} characters on {len(pages)} pages). "
                           "It is probably a scan or images. The anonymiser doesn't do OCR, so nothing was done.")
    text = "\n\n".join(f"--- page {i} ---\n{t.strip()}" for i, t in enumerate(pages, 1))
    if text.count("\ufffd") > 0.01 * len(text):
        raise InputRefused("The text in this PDF came out garbled (font encoding problem). Nothing was done.")
    return text


# ---------- detection (Presidio) ----------

def build_analyzer(cfg):
    from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
    from presidio_analyzer.nlp_engine import NlpEngineProvider

    nlp = NlpEngineProvider(nlp_configuration={
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": "en", "model_name": "en_core_web_lg"}],
        "ner_model_configuration": {
            "model_to_presidio_entity_mapping": {
                "PERSON": "PERSON", "PER": "PERSON", "ORG": "ORGANIZATION",
                "GPE": "LOCATION", "LOC": "LOCATION", "FAC": "LOCATION",
            },
            "low_confidence_score_multiplier": 0.4,
            "low_score_entity_names": [],
        },
    }).create_engine()
    analyzer = AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])

    def add(entity, regexes, score=0.85, flags=0):
        pats = [Pattern(f"{entity}_{i}", rx, score) for i, rx in enumerate(regexes)]
        rec = PatternRecognizer(supported_entity=entity, patterns=pats)
        if flags:
            rec.global_regex_flags = flags
        analyzer.registry.add_recognizer(rec)

    # Cyber-specific rules
    add("CVE", [r"\bCVE-\d{4}-\d{4,7}\b"], 0.95, re.IGNORECASE)
    add("HOSTNAME", [
        r"\b[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.(?:local|internal|corp|lan|intra|intranet|ad|int|priv|home\.arpa)\b",
        r"\b(?:dc|fs|srv|svr|fw|vpn|web|db|sql|mail|exch|app|proxy|jump|bastion|nas|esx|esxi|vm|hv|rdp|ftp|sftp|ad|ldap|siem|edr|bkp|backup)[-_]?[a-z0-9-]*\d{1,3}[a-z0-9-]*\b",
    ], 0.8, re.IGNORECASE)
    add("DOMAIN", [
        r"\b(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:com|co\.uk|org\.uk|uk|io|net|org|eu|de|fr|nl|ie|ai|tech|cloud|app|dev|security|biz|info)\b",
    ], 0.7, re.IGNORECASE)
    add("MONEY", [
        r"(?:£|\$|€)\s?\d[\d,]*(?:\.\d+)?\s?(?:k|m|bn|million|thousand)?\b",
        r"\b\d[\d,]*(?:\.\d+)?\s?(?:k|m|bn)?\s?(?:GBP|USD|EUR|pounds|dollars|euros)\b",
    ], 0.85, re.IGNORECASE)
    add("UK_POSTCODE", [r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b"], 0.6)
    add("SECRET", [
        r"(?:password|passwd|pwd|api[_ -]?key|token|secret)\s*[:=]\s*\S+",
        r"\bAKIA[0-9A-Z]{16}\b",
        r"\bsk-[A-Za-z0-9_-]{16,}\b",
    ], 0.95, re.IGNORECASE)
    add("REFERENCE", [r"\b[A-Z]{2,6}-\d{3,4}-\d{2,6}\b"], 0.8)
    add("ADDRESS", [r"\b\d{1,4}[a-z]?\s+(?:[A-Z][a-z]+\s){1,3}(?:Street|St|Road|Rd|Lane|Avenue|Ave|Way|Place|Square|Court|Park|Close|Drive|Row)\b"], 0.85)
    add("IP_ADDRESS", [r"\b(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?\b"], 0.9)

    # Known names (deny list): always replaced
    for etype, names in cfg["known"].items():
        if names:
            rx = r"\b(?:" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")\b"
            add(etype, [rx], 1.0, re.IGNORECASE)
    return analyzer


KNOWN_TYPES = {"CLIENT", "PARTNER"}


def is_allowed(text, cfg):
    t = text.strip().strip(".,;:'\"()").lower()
    t = re.sub(r"'s$", "", t)
    if not t or t in cfg["allow_lower"] or (t.endswith("s") and t[:-1] in cfg["allow_lower"]):
        return True
    # allow-listed domains and their subdomains (e.g. drelity.com, www.drelity.com)
    for a in cfg["allow_lower"]:
        if "." in a and (t == a or t.endswith("." + a) or t.endswith("@" + a)):
            return True
    return False


def detect(text, analyzer, cfg):
    known_types = set(cfg["known"].keys())
    entities = list(cfg["presidio_entities"]) + ["CVE", "HOSTNAME", "DOMAIN", "MONEY",
                                                 "UK_POSTCODE", "SECRET", "REFERENCE", "ADDRESS"] + list(known_types)
    results = analyzer.analyze(text=text, language="en", entities=list(set(entities)))
    spans = []
    pieces = []
    for r in results:
        # a name that runs over a line break is split into one piece per line,
        # and a leading "Label:" (e.g. "Client: Acme") is dropped
        pos = r.start
        for line in text[r.start:r.end].split("\n"):
            s, e = pos, pos + len(line)
            m = re.match(r"\s*[A-Za-z ]{2,20}:\s+", line) if "\n" in text[r.start:r.end] else None
            if m:
                s += m.end()
            if text[s:e].strip():
                pieces.append((s, e, r))
            pos = e + 1
    for start, end, r in pieces:
        frag = text[start:end]
        if r.score < cfg.get("min_score", 0.4) and r.entity_type not in known_types:
            continue
        if is_allowed(frag, cfg):
            continue
        if r.entity_type in ("PERSON", "ORGANIZATION", "LOCATION") and len(frag.strip()) < 2:
            continue
        if PLACEHOLDER_RE.fullmatch(frag.strip()):
            continue
        prio = 0 if r.entity_type in known_types else 1
        spans.append((start, end, r.entity_type, r.score, prio))

    # known names first, then longest, then highest score; no overlaps
    spans.sort(key=lambda s: (s[4], -(s[1] - s[0]), -s[3]))
    chosen = []
    for s in spans:
        if all(s[1] <= c[0] or s[0] >= c[1] for c in chosen):
            chosen.append(s)

    mode = cfg.get("cve_mode", "with_client")
    has_party = any(c[2] in ("PERSON", "ORGANIZATION") or c[2] in known_types for c in chosen)
    if mode == "never" or (mode == "with_client" and not has_party):
        chosen = [c for c in chosen if c[2] != "CVE"]
    return sorted(chosen)


# ---------- replacement ----------

def norm(value):
    v = value.strip().strip(".,;:'\"()").lower()
    return re.sub(r"'s$", "", v)


class Mapper:
    def __init__(self, cfg):
        self.labels = cfg["labels"]
        self.by_value = {}   # (label, normalised value) -> placeholder
        self.mapping = {}    # placeholder -> original text
        self.counts = {}

    def placeholder(self, etype, value):
        label = self.labels.get(etype, etype)
        key = (label, norm(value))
        if label == "PERSON" and key not in self.by_value:
            # "Owen" after "Owen Price" (or the reverse) gets the same placeholder
            for (lab, val), ph in self.by_value.items():
                if lab == "PERSON" and (len(norm(value).split()) == 1 and norm(value) in val.split()
                                        or len(val.split()) == 1 and val in norm(value).split()):
                    self.by_value[key] = ph
                    return ph
        if key not in self.by_value:
            self.counts[label] = self.counts.get(label, 0) + 1
            ph = f"[{label}_{self.counts[label]}]"
            self.by_value[key] = ph
            self.mapping[ph] = value.strip()
        return self.by_value[key]


def apply_spans(text, spans, mapper):
    out, last = [], 0
    for start, end, etype, *_ in spans:
        frag = text[start:end]
        # keep surrounding whitespace/punctuation that detectors sometimes include
        lead = len(frag) - len(frag.lstrip())
        trail = len(frag) - len(frag.rstrip())
        core = frag.strip()
        m = re.match(r"(?i)the\s+", core)
        if m and etype in ("ORGANIZATION", "LOCATION"):
            lead += m.end()
            core = core[m.end():]
        out.append(text[last:start + lead])
        out.append(mapper.placeholder(etype, core))
        last = end - trail
    out.append(text[last:])
    return "".join(out)


STOPWORDS = {"the", "and", "or", "of", "to", "for", "with", "by", "from", "dear", "hi", "hello", "mr", "mrs",
             "ms", "dr", "page", "signed", "between", "contact", "presented", "prepared"}
cfg_ref = [None]


def sweep_repeats(text, mapper):
    """Replace any later bare mention of a value already mapped (e.g. 'Northgate' after 'Northgate Secure')."""
    pairs = list(mapper.mapping.items())
    # first and last names of people already found
    for ph, original in list(pairs):
        if ph.startswith("[PERSON_"):
            pairs += [(ph, part) for part in original.split() if len(part) >= 3 and part[0].isupper()]
    full_values = set(mapper.mapping.values())
    for ph, original in sorted(pairs, key=lambda kv: -len(kv[1])):
        if len(original) < 3:
            continue
        is_name_part = ph.startswith("[PERSON_") and original not in full_values

        def swap(m, ph=ph, is_name_part=is_name_part):
            if is_name_part:
                # "Jane Carter" after "Tom Carter": a different person with the same surname
                prev = re.search(r"\b([A-Z][a-z]+)\s+$", text[:m.start()])
                if prev and not is_allowed(prev.group(1), cfg_ref[0]) and prev.group(1).lower() not in STOPWORDS:
                    return m.group(0)  # handled below as a new person
            return ph

        text = re.sub(r"(?<![\w\[])" + re.escape(original) + r"(?![\w\]])", swap, text, flags=re.IGNORECASE)
        if is_name_part:
            for m in list(re.finditer(r"\b([A-Z][a-z]+)\s+" + re.escape(original) + r"\b", text)):
                first = m.group(1)
                if is_allowed(first, cfg_ref[0]) or first.lower() in STOPWORDS:
                    continue
                new_ph = mapper.placeholder("PERSON", m.group(0))
                text = text.replace(m.group(0), new_ph)
    return text


# ---------- second pass: local Qwen ----------

QWEN_PROMPT = """Extract every named entity from the text below.

Include:
- people (full names and first names on their own)
- companies, organisations, clients, partners, suppliers, competitors
- product and project names
- places, offices, street addresses
- server names, hostnames, domains, email addresses
- money amounts and deal values
- dates and percentages (label them DATE or PERCENT)

Copy each item exactly as it is written in the text. Include everything, even names that seem public or unimportant.

Example
Text: Spoke to Jane at Acme Ltd about their Falcon rollout in Bristol, budget £20k.
Items: Jane (PERSON), Acme Ltd (ORGANIZATION), Falcon (PRODUCT), Bristol (LOCATION), £20k (MONEY)

TEXT:
<<<
{text}
>>>"""

QWEN_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"text": {"type": "string"},
                       "type": {"type": "string",
                                "enum": ["PERSON", "ORGANIZATION", "PRODUCT", "HOSTNAME",
                                         "DOMAIN", "LOCATION", "MONEY", "SECRET",
                                         "DATE", "PERCENT", "OTHER"]}},
        "required": ["text", "type"]}}},
    "required": ["items"],
}


CURRENCY_RE = re.compile(r"(£|\$|€|GBP|USD|EUR|pounds|dollars|euros)", re.IGNORECASE)
GENERIC_RE = re.compile(r"^(Q[1-4]|H[12]|FY\d{2,4}|\d+(\.\d+)?%|\d{1,2} \w+ \d{4}|\d{4})$", re.IGNORECASE)


def keep_qwen_item(frag, etype, cfg):
    """Qwen over-tags. Keep only items that are plausibly sensitive."""
    if etype in ("DATE", "PERCENT") or GENERIC_RE.match(frag):
        return False
    if etype == "MONEY" and not CURRENCY_RE.search(frag):
        return False
    words = re.findall(r"[A-Za-z][\w&.-]*", frag)
    # needs at least one capitalised word that isn't on the allow list ("NIS2 readiness service" is dropped)
    if etype in ("PERSON", "ORGANIZATION", "PRODUCT", "LOCATION", "OTHER"):
        if not any(w[0].isupper() and not is_allowed(w, cfg) for w in words):
            return False
    return True


def qwen_pass(original, text, mapper, cfg):
    body = json.dumps({
        "model": cfg["qwen_model"],
        "messages": [{"role": "user", "content": QWEN_PROMPT.format(text=original)}],
        "format": QWEN_SCHEMA,
        "think": False,
        "stream": False,
        "options": {"temperature": 0, "num_ctx": 16384},
    }).encode()
    req = urllib.request.Request(cfg["ollama_url"].rstrip("/") + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            content = json.loads(resp.read())["message"]["content"]
        items = json.loads(content).get("items", [])
        if DEBUG:
            print("--- Qwen raw reply ---\n" + content + "\n----------------------", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        sys.exit(f"STOPPED: Qwen pass failed ({e}). Is Ollama running? Start it with: ollama serve\n"
                 "Nothing was written. Do not rerun with --no-qwen to get round this.")
    added = []
    for item in items:
        frag = (item.get("text") or "").strip()
        etype = "OTHER" if item.get("type") == "OTHER" else item.get("type", "OTHER")
        if len(frag) < 2 or PLACEHOLDER_RE.search(frag) or is_allowed(frag, cfg):
            continue
        if not keep_qwen_item(frag, item.get("type", "OTHER"), cfg):
            if DEBUG:
                print(f"  dropped (not sensitive): {frag!r} [{item.get('type')}]", file=sys.stderr)
            continue
        if frag.lower() not in original.lower():
            if DEBUG:
                print(f"  skipped (not in the original text): {frag!r}", file=sys.stderr)
            continue  # model invented it; ignore
        if frag.lower() not in text.lower():
            continue  # already replaced by Presidio
        ph = mapper.placeholder(etype, frag)
        text = re.sub(r"(?<![\w\[])" + re.escape(frag) + r"(?![\w\]])", ph, text, flags=re.IGNORECASE)
        added.append((ph, frag))
    return text, added


# ---------- commands ----------

def anonymise_text(text, analyzer, cfg, use_qwen=False):
    cfg_ref[0] = cfg
    mapper = Mapper(cfg)
    spans = detect(text, analyzer, cfg)
    out = apply_spans(text, spans, mapper)
    out = sweep_repeats(out, mapper)
    added = []
    if use_qwen:
        out, added = qwen_pass(text, out, mapper, cfg)
    return out, mapper, added


def cmd_anonymise(args):
    cfg = load_config()
    src = Path(args.file)
    try:
        text = read_input(src)
    except InputRefused as e:
        sys.exit(f"STOPPED: {e}\nNothing was written.")
    use_qwen = not args.no_qwen
    if args.no_qwen:
        print("WARNING: Qwen pass skipped (--no-qwen). Names the rules don't know may slip through.",
              file=sys.stderr)
    out, mapper, added = anonymise_text(text, build_analyzer(cfg), cfg, use_qwen)
    job = dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + re.sub(r"\W+", "-", src.stem)[:30]
    MAP_DIR.mkdir(parents=True, exist_ok=True)
    (MAP_DIR / f"{job}.json").write_text(json.dumps(
        {"job": job, "source": str(src), "qwen": use_qwen, "mapping": mapper.mapping}, indent=2))
    dest = src.with_name(src.stem + ".anon.md")
    dest.write_text(out)
    print(f"Anonymised: {dest}")
    print(f"Job: {job}  ({len(mapper.mapping)} items replaced, {len(added)} by Qwen)")
    if args.show:
        for ph, orig in mapper.mapping.items():
            print(f"  {ph:<14} {orig}")
    print("Read the .anon.md file before you paste it anywhere.")


def latest_job():
    jobs = sorted(MAP_DIR.glob("*.json"))
    if not jobs:
        sys.exit("No jobs found in ~/.anonymiser/mappings")
    return jobs[-1].stem


def cmd_restore(args):
    job = args.job or latest_job()
    data = json.loads((MAP_DIR / f"{job}.json").read_text())
    mapping = data["mapping"]
    src = Path(args.file)
    if src.suffix.lower() == ".pdf":
        sys.exit("STOPPED: restore works on the text reply (.md or .txt), not on a PDF.\nNothing was written.")
    try:
        text = read_input(src)
    except InputRefused as e:
        sys.exit(f"STOPPED: {e}\nNothing was written.")
    unknown = set()

    def swap(m):
        ph = m.group(0)
        if ph in mapping:
            return mapping[ph]
        unknown.add(ph)
        return ph

    out = PLACEHOLDER_RE.sub(swap, text)
    dest = src.with_name(src.stem.replace(".anon", "") + ".restored.md")
    dest.write_text(out)
    print(f"Restored: {dest}  (job {job})")
    if unknown:
        print("Placeholders the reply invented (not in the mapping): " + ", ".join(sorted(unknown)))


def cmd_test(args):
    cfg = load_config(test=True)
    analyzer = build_analyzer(cfg)
    key = yaml.safe_load((HERE / "tests" / "key.yaml").read_text())
    rows, leaks_total, must_total, over_total, keep_total = [], 0, 0, 0, 0
    for name, spec in key.items():
        text = (HERE / "tests" / "docs" / name).read_text()
        out, mapper, added = anonymise_text(text, analyzer, cfg, args.qwen)
        must = spec.get("remove", [])
        keep = spec.get("keep", [])
        leaks = [m for m in must if m.lower() in out.lower()]
        over = [k for k in keep if k.lower() not in out.lower()]
        leaks_total += len(leaks); must_total += len(must)
        over_total += len(over); keep_total += len(keep)
        rows.append((name, len(must), len(leaks), leaks, len(over), over))
    # input safety: PDFs, encrypted files, scans, binary
    input_rows = []
    ikey_path = HERE / "tests" / "inputs" / "key.yaml"
    if ikey_path.exists():
        for name, spec in (yaml.safe_load(ikey_path.read_text()) or {}).items():
            path = HERE / "tests" / "inputs" / name
            try:
                text = read_input(path)
                refused = None
            except InputRefused as e:
                text, refused = None, str(e).split(".")[0]
            if spec.get("refuse"):
                ok = refused is not None
                input_rows.append((name, "refuse", "pass" if ok else "FAIL: was processed", refused or ""))
            elif refused:
                input_rows.append((name, "anonymise", "FAIL: refused", refused))
            else:
                out, _, _ = anonymise_text(text, analyzer, cfg, args.qwen)
                leaks = [m for m in spec.get("remove", []) if m.lower() in out.lower()]
                input_rows.append((name, "anonymise", "pass" if not leaks else "FAIL", "; ".join(leaks)))
    mode = "presidio+qwen" if args.qwen else "presidio"
    caught = must_total - leaks_total
    lines = [f"# Anonymiser test, {mode}, {dt.date.today()}", "",
             f"**Caught {caught} of {must_total} sensitive items ({caught / max(must_total, 1):.0%}). "
             f"Leaks: {leaks_total}. Over-redacted: {over_total} of {keep_total} words that should stay.**", "",
             "| Doc | Sensitive items | Leaked | What leaked | Over-redacted | What |",
             "|---|---|---|---|---|---|"]
    for name, n, nl, leaks, no, over in rows:
        lines.append(f"| {name} | {n} | {nl} | {'; '.join(leaks)} | {no} | {'; '.join(over)} |")
    if input_rows:
        lines += ["", "## Input safety (PDFs, encryption, scans, binary)", "",
                  "| File | Expected | Result | Detail |", "|---|---|---|---|"]
        lines += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in input_rows]
    report = "\n".join(lines) + "\n"
    dest = HERE / "tests" / f"results-{dt.date.today()}-{mode}.md"
    dest.write_text(report)
    print(report)
    print(f"Saved: {dest}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("anonymise"); a.add_argument("file")
    a.add_argument("--qwen", action="store_true", help="kept for old commands; Qwen is now on by default")
    a.add_argument("--no-qwen", action="store_true", help="skip the Qwen pass (humans only, with a reason)")
    a.add_argument("--show", action="store_true")
    a.add_argument("--debug", action="store_true", help="print Qwen's raw reply")
    r = sub.add_parser("restore"); r.add_argument("file"); r.add_argument("--job")
    t = sub.add_parser("test"); t.add_argument("--qwen", action="store_true")
    args = p.parse_args()
    global DEBUG
    DEBUG = getattr(args, "debug", False)
    {"anonymise": cmd_anonymise, "restore": cmd_restore, "test": cmd_test}[args.cmd](args)


if __name__ == "__main__":
    main()
