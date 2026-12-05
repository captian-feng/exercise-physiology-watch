"""Regression checks for same-day and incremental search exports."""
import json
import tempfile
import unittest
from pathlib import Path

from build_pages import DATASET_TAG, validate
from static_site import bucket_for, write_search_index


class IncrementalIndexTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.records = [
            {"doi": f"10.12345/fixture.{number}", "en": f"Cycling study {number}", "tier": "core"}
            for number in range(600)
        ]

    def make_build(self, records):
        manifest = write_search_index(records, "2026-12-05", self.root)
        dataset = {"total_records": len(records), "updated": manifest["version"], "search_index": manifest,
                   "core_total": len(records), "records": records[:300]}
        (self.root / "index.html").write_text(DATASET_TAG + json.dumps(dataset) + "</script>", encoding="utf-8")
        validate(self.root, minimum=1)
        return manifest

    def test_no_change_reuses_every_tile_even_if_catalog_order_changes(self):
        first = self.make_build(self.records)
        second = self.make_build(list(reversed(self.records)))
        self.assertEqual(first, second)

    def test_new_record_changes_only_its_bucket(self):
        first = self.make_build(self.records)
        new_record = {"doi": "10.12345/new", "en": "New paper", "tier": "core"}
        second = self.make_build([new_record, *self.records])
        before, after = ({chunk["bucket"]: chunk for chunk in build["chunks"]} for build in (first, second))
        self.assertEqual([bucket for bucket in after if after[bucket] != before.get(bucket)], [bucket_for(new_record)[0]])

    def test_same_day_translation_changes_only_its_bucket(self):
        first = self.make_build(self.records)
        target = self.records[-1]
        target.update(zh="中文标题", abstract_zh="这是一份可验证的中文摘要。")
        second = self.make_build(self.records)
        self.assertEqual(first["version"], second["version"])
        self.assertNotEqual(first["revision"], second["revision"])
        changed = [b for a, b in zip(first["chunks"], second["chunks"]) if a != b]
        self.assertEqual([chunk["bucket"] for chunk in changed], [bucket_for(target)[0]])
        tile = self.root / "data" / "pages" / (changed[0]["bucket"] + "-" + changed[0]["digest"] + ".json")
        tile.write_text(tile.read_text(encoding="utf-8").replace("中文标题", "被损坏的标题"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Stale search file"):
            validate(self.root, minimum=1)

    def test_deletion_changes_only_its_bucket(self):
        first = self.make_build(self.records)
        removed = self.records[-1]
        second = self.make_build(self.records[:-1])
        before, after = ({chunk["bucket"]: chunk for chunk in build["chunks"]} for build in (first, second))
        self.assertEqual([bucket for bucket in before if before[bucket] != after.get(bucket)], [bucket_for(removed)[0]])


if __name__ == "__main__":
    unittest.main()
