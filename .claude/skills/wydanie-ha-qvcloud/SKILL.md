---
name: wydanie-ha-qvcloud
description: Użyj przy każdej zmianie kodu integracji QVCloud (custom_components/qvcloud), zwłaszcza bridge.py, cloud.py, manifest.json, strings.json lub zależności, oraz przy przygotowaniu wydania dla HACS.
---

# Zmiana i wydanie integracji ha-qvcloud

Cel: użytkownik aktualizuje przez HACS i restart HA bez regresji. Gotowe = `bash scripts/check.sh` przechodzi (raz, na końcu) i PR jest otwarty bez scalania.

1. **Klucz strumienia.** Producent rotuje go bez uprzedzenia (awaria 2026-11-28). Każda zmiana w `bridge.py` lub `cloud.py` wymaga testu w `tests/test_key_recovery.py`, który obejmuje nową ścieżkę.
2. **Wersja.** Podbij `version` w `manifest.json` (semver) tylko przy zmianie zachowania. Zależności przypięte przez `==`. `manifest.json` i `hacs.json` wymagają przeglądu Bartosza.
3. **Tłumaczenia.** Zmiana `strings.json` = te same klucze w `translations/en.json` i `translations/pl.json`.
4. **Przycisk bramki/furtki** jest domyślnie wyłączony. Nie zmieniaj tego bez wyraźnej prośby Bartosza.
5. **Dane prywatne.** Repo jest publiczne: żadnych adresów IP domowych, kluczy strumienia, PIN-ów, tokenów ani danych konta. W testach adresy z zakresu 192.0.2.0/24.
6. **Dowód.** W opisie PR podaj plik i linię dla twierdzeń o zachowaniu kodu.
7. **Nie edytuj** `tests/acceptance/`, `scripts/check.sh`, `.github/`, `.claude/` bez prośby Bartosza.
8. Użytkownik po wydaniu: aktualizacja przez HACS + restart HA. Opisz to w PR, jeśli zmienia się zachowanie.
