# Instrukcje przeglądu PR

Najgorszy skutek błędu w tym repo: integracja psuje się u użytkownika po aktualizacji przez HACS albo repo publicznie ujawnia dane domowe (adres IP, klucze, PIN, tokeny). Dane prywatne w diffie to zawsze Ważne.

- Twierdzenie o zachowaniu kodu wymaga pliku i linii jako dowodu.
- Zmiana w `bridge.py` lub `cloud.py` (klucz strumienia, odzyskiwanie klucza): sprawdź, że `tests/test_key_recovery.py` pokrywa nową ścieżkę. Awaria z rotacją klucza już raz zepsuła obraz.
- Zmiana `strings.json`: tłumaczenia `en.json` i `pl.json` muszą mieć te same klucze.
- Zmiana zależności lub `manifest.json`: wersja przypięta (`==`), a `version` podbita, jeśli zmienia się zachowanie.
- Przycisk bramki/furtki jest domyślnie wyłączony; każda zmiana tego zachowania jest Ważna.
- Pomiń to, co sprawdza CI (`scripts/check.sh`, hassfest, HACS).
- Styl i nazwy to Nit, najwyżej pięć.
