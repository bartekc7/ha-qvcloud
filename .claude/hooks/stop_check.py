#!/usr/bin/env python3
"""Hook Stop: przed zakończeniem tury uruchamia scripts/check.sh, ale tylko gdy pliki się zmieniły.

- Brak zmian w drzewie roboczym = nic nie uruchamiamy.
- Ten sam stan co przy ostatnim udanym checku (zapisany w .git) = nie uruchamiamy ponownie.
- Błąd checka = kod 2, wynik wraca do Claude. stop_hook_active chroni przed pętlą.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = {}
    if data.get("stop_hook_active"):
        return 0
    root = Path(run(["git", "rev-parse", "--show-toplevel"]).stdout.strip() or ".")
    status = run(["git", "status", "--porcelain"], cwd=root).stdout
    if not status.strip():
        return 0
    diff = run(["git", "diff", "HEAD"], cwd=root).stdout
    digest = hashlib.sha256((status + diff).encode()).hexdigest()
    stamp = root / ".git" / "claude-check-ok"
    if stamp.exists() and stamp.read_text().strip() == digest:
        return 0
    try:
        result = run(["bash", "scripts/check.sh"], cwd=root, timeout=280)
    except subprocess.TimeoutExpired:
        print("scripts/check.sh przekroczył limit czasu; uruchom go ręcznie.", file=sys.stderr)
        return 2
    if result.returncode != 0:
        tail = "\n".join((result.stdout + result.stderr).splitlines()[-40:])
        print("scripts/check.sh nie przeszedł; popraw i uruchom ponownie:\n" + tail, file=sys.stderr)
        return 2
    stamp.write_text(digest)
    return 0


sys.exit(main())
