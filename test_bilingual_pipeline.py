import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bilingual_pipeline as pipeline


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE articles(id INTEGER PRIMARY KEY, doi TEXT, pmid TEXT,
                         fingerprint TEXT, data TEXT, first_seen TEXT)""")
        self.queue = Path(self.temp.name) / "queue.json.gz"
        for attr, value in [("QUEUE", self.queue),
                            ("relevance_tier", lambda item: item.get("tier"))]:
            patcher = patch.object(pipeline, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def add(self, ident, tier, en="", **fields):
        self.db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?)",
                        (ident, f"10.1234/{ident}", "", f"fp{ident}",
                         json.dumps(dict(title=f"Article {ident}", tier=tier, abstract_en=en, **fields)),
                         "2026-12-05"))

    def run_batch(self, start, key, translate, crossref=lambda _: "", seconds=1800000000, translation_limit=None):
        return pipeline.apply(self.db, start, key, translate=translate, fetch_pubmed=lambda _: {},
                              fetch_crossref=crossref, clock=lambda: seconds,
                              pause=lambda _: None, repair=0, translation_limit=translation_limit)

    def test_only_vetted_sent_and_only_complete_inserted(self):
        self.add(1, "core", "During exercise fatigue increased. " * 18, title_zh="保留人工核定标题")
        self.add(2, "core")  # Source has no abstract; it must not be sent or published.
        self.add(3, "", "Not in scope. " * 18)
        def translator(items, key):
            self.assertEqual([item["title"] for item in items], ["Article 1"])
            return {"1": {"title_zh": "机器翻译标题",
                          "abstract_zh": "研究考察运动期间疲劳变化，结果显示运动期间疲劳增加。" * 6}}
        result = self.run_batch(0, "fake-key", translator)
        self.assertEqual(result["published_new"], 1)
        self.assertEqual(result["pending"], 1)
        rows = dict(self.db.execute("SELECT doi,data FROM articles"))
        self.assertEqual(set(rows), {"10.1234/1", "10.1234/3"})
        self.assertEqual(json.loads(rows["10.1234/1"])["title_zh"], "保留人工核定标题")
        self.assertTrue(json.loads(rows["10.1234/1"])["bilingual_verified"])

    def test_missing_key_keeps_original_site_and_queues_new_paper(self):
        self.add(1, "core")
        self.add(2, "core", "Exercise data are available. " * 25)
        def fail(*args):
            self.fail("DeepSeek must not be called without a key")
        result = self.run_batch(1, "", fail)
        self.assertEqual(result["deepseek_key_missing"], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM articles").fetchone()[0], 1)
        self.assertNotIn("abstract_en", pipeline.load_queue()["doi:10.1234/2"]["item"])

    def test_bad_translation_is_not_published_and_can_retry(self):
        self.add(1, "core", "Oxygen uptake increased during exercise. " * 12)
        result = self.run_batch(0, "fake-key", lambda *_: {
            "1": {"title_zh": "摄氧量的变化", "abstract_zh": "摄氧量的变化"}})
        self.assertEqual(result["translation_failed_validation"], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM articles").fetchone()[0], 0)
        result = self.run_batch(0, "fake-key", lambda *_: {
            "1": {"title_zh": "运动时摄氧量的变化", "abstract_zh": "运动生理分析显示运动时摄氧量增加。" * 8}},
            crossref=lambda _: "Oxygen uptake increased during exercise. " * 12,
            seconds=1800000000 + 86401)
        self.assertEqual(result["published_new"], 1)
        self.assertFalse(pipeline.load_queue())

    def test_rollout_cap_counts_every_paper_sent_across_batches(self):
        for rid in range(1, 14):
            self.add(rid, "core", "During exercise fatigue increased. " * 18)
        batches = []
        def translator(items, key):
            batches.append(len(items))
            return {item["id"]: {"title_zh": "运动时的疲劳变化", "abstract_zh":
                "研究考察运动期间疲劳变化，结果显示运动期间疲劳增加。" * 6} for item in items}
        result = self.run_batch(0, "fake-key", translator, translation_limit=10)
        self.assertEqual(batches, [5, 5])
        self.assertEqual(result["sent_to_deepseek"], 10)
        self.assertEqual(result["published_new"], 10)
        self.assertEqual(result["pending"], 3)


if __name__ == "__main__":
    unittest.main()
