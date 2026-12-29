"""Run from repo root: python -m unittest discover -s scripts -p test_candidate_ledger.py"""
import gzip
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
import candidate_ledger as cl


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.article = dict(doi="10.1111/abc", pmid="345", title_en="VO₂, Training!",
                            title_zh="训练", journal_en="J", abstract_en="EN", abstract_zh="中文")
        self.cards = {}

    def test_alias(self):
        cl.ingest(self.cards, [dict(self.article, pmid="", doi="https://doi.org/10.1111/ABC",
                                   abstract_en="", abstract_zh="", article_type="类型待确认")], "prior", True)
        self.assertEqual(cl.ingest(self.cards, [self.article], "new"), {"changed": 1})
        replay = dict(self.article, notes="later", processed_at="tomorrow", title_en="vo2 training")
        self.assertEqual(cl.ingest(self.cards, [replay], "other"), {"repeat": 1})
        self.assertEqual(len(self.cards), 1)
        self.assertFalse(next(iter(self.cards.values()))["conflict"])

    def test_conflict(self):
        cl.ingest(self.cards, [self.article, dict(self.article, pmid="999")], "collision")
        self.assertTrue(all(c["conflict"] for c in self.cards.values()))

    def test_title_only(self):
        cl.ingest(self.cards, [self.article, dict(self.article, doi="", pmid="")], "weak")
        self.assertTrue(all(c["conflict"] for c in self.cards.values()))

    def test_no_overwrite(self):
        cl.ingest(self.cards, [self.article, dict(self.article, abstract_zh="不同")], "translation")
        card = next(iter(self.cards.values()))
        self.assertTrue(card["conflict"])
        self.assertEqual(len(card["values"]["abstract_zh"]), 2)

    def test_legacy_and_limits(self):
        cl.ingest(self.cards, [self.article], "batch")
        card = next(iter(self.cards.values()))
        self.assertEqual(cl.classify(card, {}, {}, True)[0], "unverified")
        ref = ("catalog", 1)
        index = {("pmid", "345"): {ref}}
        refs = {ref: {**cl.identity(self.article), "missing": ["abstract_zh"]}}
        self.assertEqual(cl.classify(card, index, refs), ("repair_suggestion", ["abstract_zh"]))

    def test_history(self):
        data = cl.read_json(cl.ROOT / ".ai/candidate-ledger.json")
        self.assertEqual(data["snapshot"]["110"]["events"], {"first":6, "changed":1, "repeat":20})
        cards = [r for r in data["cards"].values() if r["pmid"] == "43242817"]
        self.assertEqual(len(cards), 1)
        self.assertFalse(cards[0]["conflict"])
        self.assertEqual(cards[0]["revision"], 2)

    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            work = root/"work"
            for d in ("work", ".ai", "exclusions", "approved-records"):
                (root/d).mkdir()
            cl.atomic(root/".ai/candidate-ledger.json", {"snapshot": {}, "cards": {}})
            (root/"exclusions/x.txt").write_text("10.2000/no")
            cl.atomic(root/"approved-records/a.json", [{"pmid":"6789"}])
            (root/"pending-bilingual.json.gz").write_bytes(gzip.compress(b"{}"))
            db = sqlite3.connect(":memory:")
            db.execute("CREATE TABLE articles (id INTEGER,doi,pmid,data)")
            legacy = dict(self.article, zh_title="训练", venue="J", title_zh="", journal_en="")
            db.execute("INSERT INTO articles VALUES (1,?,?,?)", ("10.3000/a","12",json.dumps(legacy)))
            original = gzip.compress(db.serialize())
            db.close()
            catalog = root/"catalog.sqlite.gz"
            catalog.write_bytes(original)
            batch = root/"batch.json"
            cl.atomic(batch, [dict(self.article, title_en="new paper"), dict(self.article, pmid="12", doi="10.3000/a"),
                              dict(self.article, title_en="excluded", doi="10.2000/no", pmid=""),
                              dict(self.article, title_en="approved", pmid="6789", doi="")])
            report = cl.run(root, work, [batch])
            self.assertEqual(report["counts"], {"candidate":1,"covered":1,"approved":1,"excluded":1})
            self.assertEqual(len(report["pending"]), 1)
            cid = report["pending"][0]["id"]
            self.assertFalse(cl.run(root, work, [], receipts=[cid+"@1"])["pending"])
            self.assertFalse(cl.run(root, work, [batch])["pending"])
            self.assertEqual(catalog.read_bytes(), original)
            with self.assertRaises(ValueError):
                cl.run(root, work, [], receipts=[cid+"@0"])


if __name__ == "__main__":
    unittest.main()
