"""作品名井号标签归一回归（2026-11-29 用户裁决）。

同期若同时出现 `#作品名` 与 `作品名`，一律以不带井号的写法为正规名；
只有井号写法时保持原样，不能凭空剥标签。
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEEKLY_DIR = ROOT / "weekly"
ALIAS = "_weekly_hash_title"
if ALIAS not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        ALIAS, WEEKLY_DIR / "__init__.py",
        submodule_search_locations=[str(WEEKLY_DIR)],
    )
    package = importlib.util.module_from_spec(spec)
    sys.modules[ALIAS] = package
    spec.loader.exec_module(package)

titles = importlib.import_module(ALIAS + ".titles")


class HashTitleTests(unittest.TestCase):
    def test_hash_variant_merges_into_plain_title(self):
        normalizer = titles.TitleNormalizer(
            ["#きまぐれテンプテーション３", "きまぐれテンプテーション3"], {})
        canonical = normalizer.canonical("#きまぐれテンプテーション３")
        self.assertEqual("きまぐれテンプテーション3", canonical)
        self.assertEqual(canonical, normalizer.canonical("きまぐれテンプテーション3"))
        self.assertFalse(canonical.startswith("#"))

    def test_hash_variant_merges_kana_title(self):
        normalizer = titles.TitleNormalizer(
            ["#魔法戦士ソルシエルナイツ", "魔法戦士ソルシエルナイツ"], {})
        self.assertEqual("魔法戦士ソルシエルナイツ",
                         normalizer.canonical("#魔法戦士ソルシエルナイツ"))

    def test_hash_only_title_is_kept(self):
        normalizer = titles.TitleNormalizer(["#夢見るアプリ"], {})
        self.assertEqual("#夢見るアプリ", normalizer.canonical("#夢見るアプリ"))

    def test_hash_prefix_merge_is_recorded_in_evidence(self):
        normalizer = titles.TitleNormalizer(
            ["#君色パトラIF", "君色パトラIF"], {})
        merges = normalizer.evidence()["merges"]
        self.assertTrue(any(m.get("reason") == "hash_prefix" for m in merges))


if __name__ == "__main__":
    unittest.main()
