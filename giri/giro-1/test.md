---
modello: auto
tipo: file
file:
  - tests/test_i18n_catalogs.py
---
GOAL: lock the translation catalogs and the BarWidget keys with a unit test.

1. Create `tests/test_i18n_catalogs.py` with exactly this code:
```python
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "i18n"
LANGS = ("en", "it", "pt-BR")
REQUIRED = {
    "state.active",
    "state.paused",
    "state.off",
    "state.manual",
    "state.dictating",
    "state.notInstalled",
    "bar.tooltip",
    "bar.pausedToast",
}


class BarTranslationCatalogTest(unittest.TestCase):
    def load(self, lang: str) -> dict:
        path = I18N / f"{lang}.json"
        self.assertTrue(path.exists(), f"missing catalog {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertIsInstance(data, dict)
        return data

    def test_all_languages_share_the_same_keys(self) -> None:
        catalogs = {lang: self.load(lang) for lang in LANGS}
        self.assertEqual(set(catalogs["en"]), set(catalogs["it"]))
        self.assertEqual(set(catalogs["en"]), set(catalogs["pt-BR"]))
        self.assertTrue(REQUIRED.issubset(catalogs["en"]))

    def test_values_are_plain_text_with_placeholders(self) -> None:
        for lang in LANGS:
            catalog = self.load(lang)
            for key, value in catalog.items():
                self.assertIsInstance(value, str)
                self.assertTrue(value.strip(), f"{lang}.{key} is empty")
                self.assertNotIn("<", value, f"{lang}.{key} contains markup")
                self.assertNotIn(">", value, f"{lang}.{key} contains markup")
            self.assertIn("%1", catalog["bar.tooltip"])

    def test_bar_widget_uses_existing_catalog_keys(self) -> None:
        widget = (ROOT / "BarWidget.qml").read_text(encoding="utf-8")
        used = set(re.findall(r'strings\.t\("([^"]+)"\)', widget))
        self.assertTrue(used)
        for lang in LANGS:
            catalog = self.load(lang)
            self.assertTrue(used.issubset(catalog), f"{lang} misses {used - set(catalog)}")


if __name__ == "__main__":
    unittest.main()
```
2. Do nothing else.

CHECK:
- `tests/test_i18n_catalogs.py` exists with the three test methods
- the only file touched is `tests/test_i18n_catalogs.py`
