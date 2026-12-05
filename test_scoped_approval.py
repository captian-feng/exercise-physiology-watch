import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import bilingual_pipeline as bp
from screening import relevance_tier


class TestApproval(unittest.TestCase):
    def test_import_only_selected_bilingual_gate_and_related(self):
        manifest = Path(__file__).resolve().parent / "approved-records/2026-12-05-ten-day-gap.json"
        with tempfile.TemporaryDirectory() as temp, sqlite3.connect(":memory:") as db:
            base = Path(temp)
            queue = base / "pending-bilingual.json.gz"
            db.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, doi, pmid, fingerprint, data, first_seen)")
            batch = [f"10.1000/{i}" for i in range(7)]
            unrelated = {"item":{"title":"Unrelated cycling training article"}, "doi":"10.1000/old","pmid":"",
                         "fingerprint":"old","first_seen":"2026-11-01"}
            approved = bp.import_approved(db,[manifest])
            self.assertEqual(len(approved),len(batch))
            with patch.object(bp,"QUEUE",queue):
                bp.save_queue({"doi:10.1000/old":unrelated})
                calls=[]
                def send(req, secret):
                    calls.extend(x["title"] for x in req)
                    return {x["id"]:{"title_zh":"运动生理实验中文标题","abstract_zh":"健康受试者完成运动试验并记录骨骼肌反应与运动表现。" * 12} for x in req}
                stats = bp.apply(db,0,"mock",translate=send,fetch_pubmed=lambda ids:{},
                    fetch_crossref=lambda value:"Authentic exercise experiment in trained athletes. " * 35,
                    repair=0,allowed_keys=approved,pause=lambda s:None)
                self.assertEqual(stats["published_new"],7)
                self.assertEqual(len(calls),7)
                self.assertEqual(list(bp.load_queue()),["doi:10.1000/old"])
            sections = [relevance_tier(json.loads(raw)) for (raw,) in db.execute("SELECT data FROM articles")]
            self.assertEqual(sections.count("core"),5)
            self.assertEqual(sections.count("related"),2)
            self.assertIsNone(relevance_tier({"title":"An Editorial on Exercise Research","type":"Editorial",
                                              "approved_catalog_section":"related"}))


if __name__ == "__main__":
    unittest.main()
