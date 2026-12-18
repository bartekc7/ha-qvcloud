# ha-qvcloud

Integracja HACS do Home Assistant (wideodomofon Vidos / Qualvision po LAN). Repo jest publiczne.

- Gotowe = `bash scripts/check.sh` przechodzi. To samo uruchamia CI (job `check`). Zależności: `pip install -r requirements_test.txt`.
- Nie zapisuj w repo adresów IP, kluczy strumienia, PIN-ów ani danych konta: repo jest publiczne, a testy akceptacyjne to wyłapują. W testach używaj adresów z zakresu 192.0.2.0/24.
- Nie scalaj PR i nie edytuj `tests/acceptance/`, `scripts/check.sh`, `.github/`, `.claude/` bez prośby Bartosza: to bramka jakości, a CODEOWNERS wymaga jego przeglądu.
- Po zmianie wersji w `manifest.json` użytkownicy aktualizują przez HACS i restart HA; podbij `version` tylko przy zmianie zachowania.
- Klucz strumienia rotuje po stronie producenta (awaria 2026-11-28). Zmiany w `bridge.py` i `cloud.py` muszą mieć test w `tests/test_key_recovery.py`.
