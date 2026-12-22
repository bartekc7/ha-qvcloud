#!/usr/bin/env python3
"""Hook PreToolUse (Write/Edit/MultiEdit): zatrzymuje zapis danych, których nie wolno trzymać w repo.

Reguły są lustrem tests/acceptance/test_repo_contract.py, ale działają przed zapisem, a nie dopiero w CI.
Kod wyjścia 2 = zapis zablokowany, komunikat na stderr wraca do Claude.
"""
import json
import re
import sys

SKIP_PREFIXES = ()
SECRETS = {
    "token GitHub/Anthropic": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|sk-ant-[A-Za-z0-9_-]{20,})"),
    "klucz prywatny": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
# Repo jest publiczne: prywatne adresy IP blokujemy w każdym pliku (jak tests/acceptance). W testach używaj zakresu z dokumentacji (TEST-NET-1).
PRIVATE_IP = re.compile(r"\b(?:192\.168\.|10\.\d{1,3}\.\d{1,3}\.|172\.(?:1[6-9]|2\d|3[01])\.)\d{1,3}")


def texts(tool_input):
    for key in ("content", "new_string"):
        if isinstance(tool_input.get(key), str):
            yield tool_input[key]
    for edit in tool_input.get("edits") or []:
        if isinstance(edit, dict) and isinstance(edit.get("new_string"), str):
            yield edit["new_string"]


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    tool_input = data.get("tool_input") or {}
    path = str(tool_input.get("file_path", ""))
    if any(("/" + p) in path for p in SKIP_PREFIXES):
        return 0
    problems = []
    for text in texts(tool_input):
        for name, pat in SECRETS.items():
            if pat.search(text):
                problems.append(name)
        if PRIVATE_IP.search(text):
            problems.append("prywatny adres IP (w testach użyj adresów z zakresu TEST-NET-1)")
    if problems:
        print("Zapis zablokowany: " + ", ".join(sorted(set(problems))) + ". Zastąp dane nazwą logiczną lub usuń (zasady w CLAUDE.md).", file=sys.stderr)
        return 2
    return 0


sys.exit(main())
