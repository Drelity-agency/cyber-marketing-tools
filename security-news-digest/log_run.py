"""Append one row to the workspace's activity log, in its table format.

    python log_run.py WORKSPACE DRAFT.md PASS|FAIL

Code writes the log so the model can't misformat it or touch other rows
(an early run added stray pipes to existing lines).
"""
import re
import sys
from datetime import date
from pathlib import Path

vault, draft, result = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]), sys.argv[3].upper()
text = draft.read_text(encoding="utf-8")
model = (re.search(r"^model:\s*(.+)$", text, re.M) or [None, "unknown model"])[1].strip()
skill = (re.search(r"^skill:\s*(.+)$", text, re.M) or [None, "security-news-digest"])[1].strip()
rel = draft.resolve().relative_to(vault.resolve()) if vault.resolve() in draft.resolve().parents else draft.name
row = (f"| {date.today().isoformat()} | {model} | {skill}: weekly digest draft, checks {result} "
       f"| {rel} | digest | pending review | no |")
log = vault / "logs/activity-log.md"
body = log.read_text(encoding="utf-8")
log.write_text(body.rstrip("\n") + "\n" + row + "\n", encoding="utf-8")
print("logged:", row)
