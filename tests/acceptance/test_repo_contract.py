"""Testy akceptacyjne: warunki, które muszą być prawdą, żeby wydanie dla HACS było poprawne.

Nie testują logiki kamery (to robi tests/test_key_recovery.py), tylko "kontrakt" repo:
spójność metadanych, tłumaczeń i brak danych prywatnych w repozytorium.
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMP = ROOT / "custom_components" / "qvcloud"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def flat_keys(data, prefix=""):
    for key, value in data.items():
        if isinstance(value, dict):
            yield from flat_keys(value, f"{prefix}{key}.")
        else:
            yield f"{prefix}{key}"


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = load(COMP / "manifest.json")

    def test_domain_matches_directory(self):
        # HA ładuje integrację po nazwie katalogu; rozjazd = integracja się nie załaduje.
        self.assertEqual(self.manifest["domain"], COMP.name)

    def test_version_is_semver(self):
        # HACS wymaga wersji do wykrycia aktualizacji.
        self.assertRegex(self.manifest["version"], r"^\d+\.\d+\.\d+$")

    def test_requirements_are_pinned(self):
        # Niezapinowana zależność może po cichu zepsuć integrację po jej aktualizacji.
        for req in self.manifest["requirements"]:
            self.assertIn("==", req, f"zależność bez przypiętej wersji: {req}")

    def test_config_flow_enabled_and_files_exist(self):
        self.assertTrue(self.manifest["config_flow"])
        self.assertTrue((COMP / "config_flow.py").is_file())

    def test_hacs_json_valid(self):
        hacs = load(ROOT / "hacs.json")
        self.assertIn("name", hacs)


class TranslationTests(unittest.TestCase):
    def test_translations_have_same_keys_as_strings(self):
        # Brakujący klucz w tłumaczeniu = pusty tekst w formularzu konfiguracji.
        base = set(flat_keys(load(COMP / "strings.json")))
        for path in (COMP / "translations").glob("*.json"):
            with self.subTest(language=path.stem):
                self.assertEqual(base, set(flat_keys(load(path))))


class NoPrivateDataTests(unittest.TestCase):
    """Repo jest publiczne: nie może zawierać adresów domowych, kluczy ani tokenów."""

    PATTERNS = {
        "adres IP z sieci prywatnej": re.compile(
            r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"
        ),
        "token GitHub": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
        "klucz prywatny": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    }

    def test_no_private_data_in_tracked_text_files(self):
        suffixes = {".py", ".json", ".md", ".yml", ".yaml", ".sh", ".txt"}
        skip_dirs = {".git", "__pycache__", ".pytest_cache", ".venv"}
        this_file = Path(__file__).resolve()
        for path in ROOT.rglob("*"):
            if not path.is_file() or path.suffix not in suffixes:
                continue
            if skip_dirs & set(path.relative_to(ROOT).parts) or path.resolve() == this_file:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for name, pattern in self.PATTERNS.items():
                with self.subTest(file=str(path.relative_to(ROOT)), check=name):
                    self.assertIsNone(pattern.search(text))


if __name__ == "__main__":
    unittest.main()
