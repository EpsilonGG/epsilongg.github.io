import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import xreader_local_fetch as local


def line(key, text="body"):
    return json.dumps({"identity_key": key, "content": text}, ensure_ascii=False)


class LocalFetchTests(unittest.TestCase):
    def test_read_accounts_and_shards(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "accounts.yaml"
            path.write_text("accounts:\n  - username: alice\n  - username: bob\n  - username: carol\n",
                            encoding="utf-8", newline="\n")
            self.assertEqual(["alice", "bob", "carol"], local.read_accounts(path))
            groups = local.split_shards(["a", "b", "c", "d", "e"], 2)
            self.assertEqual([["a", "c", "e"], ["b", "d"]], groups)

    def test_merge_items_dedups_and_preserves_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / "items" / "x.jsonl"
            dest.parent.mkdir(parents=True)
            dest.write_text(line("x:1", "original") + "\n", encoding="utf-8", newline="\n")
            first = root / "a.jsonl"
            second = root / "b.jsonl"
            first.write_text("\n".join([line("x:1", "duplicate"), line("x:2")]) + "\n",
                             encoding="utf-8", newline="\n")
            second.write_text("\n".join([line("x:2", "again"), line("x:3")]) + "\n",
                              encoding="utf-8", newline="\n")
            self.assertEqual(2, local.merge_items(dest, [first, second]))
            rows = [json.loads(x) for x in dest.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(["x:1", "x:2", "x:3"], [r["identity_key"] for r in rows])
            self.assertEqual("original", rows[0]["content"])

    def test_merge_items_does_not_rewrite_when_nothing_new(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / "x.jsonl"
            dest.write_text(line("x:1") + "\n", encoding="utf-8", newline="\n")
            source = root / "same.jsonl"
            source.write_text(line("x:1", "other") + "\n", encoding="utf-8", newline="\n")
            self.assertEqual(0, local.merge_items(dest, [source]))
            self.assertEqual(1, len(dest.read_text(encoding="utf-8").splitlines()))

    def test_fetch_kind_merges_shards_and_reports_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            (repo / "config").mkdir(parents=True)
            (repo / "accounts.yaml").write_text(
                "accounts:\n  - username: a\n  - username: b\n  - username: c\n  - username: d\n",
                encoding="utf-8", newline="\n")
            (repo / "config" / "config.yaml").write_text("storage:\n  data_dir: data\n",
                                                         encoding="utf-8", newline="\n")
            xreader = root / "xreader"
            python = root / "python.exe"

            def fake_shard(python, repo, cfg, handles, workdir, proxy, timeout, limit):
                workdir.mkdir(parents=True, exist_ok=True)
                items = workdir / "items"
                items.mkdir(exist_ok=True)
                (items / "x.jsonl").write_text(
                    "\n".join(line("x:" + h) for h in handles) + "\n",
                    encoding="utf-8", newline="\n")
                return {"handles": len(handles), "rc": 0, "error": ""}

            with mock.patch.object(local, "run_shard", side_effect=fake_shard):
                summary = local.fetch_kind(
                    "voice", repo, xreader, python, shards=2, parallel=2,
                    proxy=None, timeout=10, limit=20, account_limit=None,
                    run_root=root / "runs" / "stamp", dry_run=False,
                )
            self.assertEqual(4, summary["accounts"])
            self.assertEqual(4, summary["new_items"])
            self.assertEqual(0, summary["failed_shards"])
            dest = xreader / "data" / "items" / "x.jsonl"
            self.assertEqual(4, len(dest.read_text(encoding="utf-8").splitlines()))

    def test_failed_shard_is_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            (repo / "config").mkdir(parents=True)
            (repo / "accounts.yaml").write_text("accounts:\n  - username: a\n",
                                                encoding="utf-8", newline="\n")
            (repo / "config" / "config.yaml").write_text("storage:\n  data_dir: data\n",
                                                         encoding="utf-8", newline="\n")
            with mock.patch.object(local, "run_shard", return_value={"handles": 1, "rc": 1, "error": "boom"}):
                summary = local.fetch_kind(
                    "voice", repo, root / "xreader", root / "python.exe",
                    shards=1, parallel=1, proxy=None, timeout=10, limit=20,
                    account_limit=None, run_root=root / "runs" / "stamp", dry_run=False,
                )
            self.assertEqual(1, summary["failed_shards"])


if __name__ == "__main__":
    unittest.main()
