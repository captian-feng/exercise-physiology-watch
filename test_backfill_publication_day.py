import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import bilingual_pipeline
import backfill_publication_day as backfill


class DayBackfill(unittest.TestCase):
    def test_exact_date_source_required_and_preserves_pretranslated(self):
        with tempfile.TemporaryDirectory() as directory, sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE articles(id integer primary key,doi,pmid,fingerprint,data,first_seen)")
            chosen = "2026-12-05"
            abstract = "Participants completed cycling exercise and muscle oxygenation was measured. " * 10
            good = dict(title_zh="肌氧循环测试", abstract_zh="本研究记录自行车运动和肌肉氧合反应，分析主要指标。" * 10)
            rows = {}
            for label, day, extra in [
                ("today", chosen, {"abstract_en": abstract}),
                ("existing", chosen, good),
                ("absent", chosen, {}),
                ("before", "2026-12-04", {"abstract_en": abstract}),
            ]:
                doi = "10.1234/" + label
                rows[label] = {"doi": doi, "title": "Cycling responses " + label, **extra}
                db.execute("INSERT INTO articles(doi, pmid, fingerprint, data, first_seen) VALUES(?,?,?,?,?)",
                           (doi, "", "", json.dumps(rows[label], ensure_ascii=False), day))
            item = {"doi": "10.1234/queued", "title": "Cycling new", "abstract_en": abstract}
            queued = bilingual_pipeline.row_dict(item["doi"], "", "", item, chosen)
            calls = []

            def send(req, _):
                calls.extend(paper["title"] for paper in req)
                return {paper["id"]: good for paper in req}

            with patch.object(bilingual_pipeline, "QUEUE", Path(directory) / "queue.json.gz"), \
                 patch.object(backfill, "relevance_tier", return_value="core"):
                bilingual_pipeline.save_queue({"doi:10.1234/queued": queued})
                result = backfill.run(db, chosen, "fake", send=send, workers=1,
                                      fetch_crossref=lambda doi: abstract if doi.endswith("queued") else "",
                                      fetch_europe=lambda *args: "")
                self.assertEqual(bilingual_pipeline.load_queue(), {})
            self.assertEqual(set(calls), {"Cycling responses today", "Cycling new"})
            counts = {record["doi"].split("/")[-1]: record["status"] for record in result.values()}
            self.assertEqual(counts, {"today": "repaired_live", "existing": "already_complete",
                                      "absent": "no_public_source_abstract", "queued": "published_new"})
            self.assertEqual(json.loads(db.execute("SELECT data FROM articles WHERE doi='10.1234/before'").fetchone()[0]),
                             rows["before"])
            self.assertEqual(json.loads(db.execute("SELECT data FROM articles WHERE doi='10.1234/existing'").fetchone()[0]),
                             rows["existing"])


if __name__ == "__main__":
    unittest.main()
