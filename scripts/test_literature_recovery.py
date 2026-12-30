import json
import tempfile
from pathlib import Path
import os
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import candidate_ledger as ledger
import literature_recovery as rec
import recovery_sources as src
import recovery_state as state


class FreeOnly(unittest.TestCase):
    def setUp(self):
        self.usage=dict(daily_budget_usd=1, daily_used_usd=0, daily_remaining_usd=1,
                        prepaid_balance_usd=0, endpoint_costs_usd={"list":0.0001})
        self.calls=[]
        self.headers={"x-ratelimit-cost-usd":"0.0001","x-ratelimit-limit-usd":"1",
                      "x-ratelimit-remaining-usd":"0.9999","x-ratelimit-prepaid-remaining-usd":"0"}
        self.params=dict(filter="x",cursor="*",select="title",per_page=100)
        def get(url,params,key):
            self.calls.append(url)
            if url.endswith("rate-limit"):
                return {"rate_limit":self.usage},{}
            return {"results":[], "meta":{"count":0}},self.headers
        self.api=src.OpenAlex("test",get)

    def test_missing_key(self):
        with self.assertRaises(src.Stop):
            src.OpenAlex("",self.api.get).page(self.params)
        self.assertFalse(self.calls)

    def test_quota_then_list(self):
        self.api.page(self.params)
        self.assertEqual(self.calls,[src.OA+"rate-limit",src.OA+"works"])
        self.assertEqual(self.api.cost,src.MAX_PAGE_COST)

    def test_quota_before_every_page(self):
        self.api.page(self.params)
        self.usage.update(daily_remaining_usd=.05,daily_used_usd=.95)
        with self.assertRaisesRegex(src.Stop,"daily_reserve"):
            self.api.page(self.params)
        self.assertEqual(self.api.pages,1)

    def test_fail_closed(self):
        for override in [{"daily_budget_usd":20},{"prepaid_balance_usd":1},
                         {"endpoint_costs_usd":{"list":0.001}},{"daily_used_usd":"NaN"},
                         {"prepaid_balance_usd":None},{"daily_remaining_usd":0.01}]:
            with self.subTest(override=override):
                self.setUp()
                self.usage.update(override)
                with self.assertRaises(src.Stop):
                    self.api.page(self.params)
                self.assertEqual(self.api.pages,0)

    def test_headers_required(self):
        self.headers.clear()
        with self.assertRaises(src.Stop):
            self.api.page(self.params)
        with self.assertRaises(src.Stop):
            self.api.page(self.params)
        self.assertEqual(self.api.pages,1)

    def test_no_retry(self):
        for msg in ("http_429","http_503","non_json"):
            def get(*args):
                raise src.Stop(msg)
            oa=src.OpenAlex("test",get)
            with self.assertRaisesRegex(src.Stop,msg):
                oa.page(self.params)
            self.assertEqual(oa.stop,msg)

    @patch("recovery_sources.time.sleep")
    def test_issn(self,_):
        with patch.object(self.api,"page",return_value={"meta":{"count":1},"results":[
            {"doi":"https://doi.org/10.1234/A","ids":{"pmid":"https://pubmed.ncbi.nlm.nih.gov/123/"},
             "title":"test","primary_location":{"source":{"issn":["1234-5678"]}}}]}):
            row=list(self.api.rows(["1234-5678"],"2026-12-01","2026-12-30"))[0]
            self.assertEqual((row["doi"],row["pmid"]),("10.1234/a","123"))
            with self.assertRaises(src.Stop):
                list(self.api.rows(["1234-5679"],"2026-12-01","2026-12-30"))

    @patch("recovery_sources.time.sleep")
    def test_page_truncated(self,_):
        with patch.object(self.api,"page",return_value={"meta":{"count":10},"results":[]}):
            with self.assertRaises(src.Stop):
                list(self.api.rows(["1234-5678"],"2026-12-01","2026-12-30"))


class Recovery(unittest.TestCase):
    def test_short_page_split(self):
        with patch.object(src,"_crossref_range",side_effect=[src.Stop("incomplete_page"),[1],[2]]) as get:
            self.assertEqual(list(src.crossref(["x"],"2026-12-01","2026-12-30")),[1,2])
            self.assertEqual(get.call_args_list[1].args[2],"2026-12-15")
            self.assertEqual(get.call_args_list[2].args[1],"2026-12-16")
        self.assertEqual(src.paper("","","<i>Training</i> &amp; recovery")["title"],"Training & recovery")

    def test_state(self):
        c={"day":"2026-12-30","seen":{"0"*32:"2026-12-29"},"retry":{"OpenAlex|J":"2026-12-01"}}
        self.assertEqual(state.decode(state.encode(c)),c)

    @patch("builtins.print",lambda *args, **kwargs: None)
    def test_free_cache_only(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{"RUNNER_TEMP":d,"GITHUB_OUTPUT":d+"/out","GITHUB_REPOSITORY":"local/test"}):
            saved={"day":"2026-12-30","seen":{"c"*32:"2026-12-29"},"retry":{}}
            state.write(Path(d),saved)
            with patch("recovery_state.subprocess.run") as get:
                get.return_value.stdout=json.dumps({"active_caches_size_in_bytes":9_990_000_000})
                state.prepare()
                self.assertFalse((Path(d)/"out").exists())
                get.return_value.stdout=json.dumps({"active_caches_size_in_bytes":0})
                state.prepare()
                self.assertEqual(state.load(Path(d)),saved)

    def test_alert(self):
        day=date(2026,12,30)
        rows={("RSS 1","J"):"HTTP Error 503",("Crossref","J"):"0",("PubMed","全部重点刊"):"2"}
        bad,names,streak,issues=rec.diagnostics([(day,rows),(day-timedelta(days=1),rows)],{"J"},day)
        self.assertIn("J",names)
        self.assertEqual(streak,1)
        self.assertEqual(bad[0][-1],"503")

    @patch("literature_recovery.pubmed",return_value=[])
    @patch("literature_recovery.crossref",return_value=[])
    def test_retry(self,*_):
        day=date(2026,12,30)
        key="OpenAlex|J"
        api=src.OpenAlex("test")
        with patch.object(api,"rows",side_effect=src.Stop("http_429")):
            _,_,retry=rec.coverage({"J":["x"]},[],{"J"},day,{},api,1e15)
        self.assertEqual(retry[key],"2026-11-16")
        with patch.object(api,"rows",return_value=[]):
            stats,_,next_retry=rec.coverage({"J":["x"]},[],set(),day+timedelta(days=1),{"retry":retry},api,1e15)
        self.assertEqual(stats[key]["start"],retry[key])
        self.assertEqual(next_retry,{})

    @patch("literature_recovery.relevance_tier",return_value="core")
    def test_duplicates(self,_):
        a=dict(title="Trial",journal="J",source="PubMed",date="",doi="10.1234/a",pmid="12")
        b=dict(a,source="Crossref",pmid="")
        day=date(2026,12,30)
        refs=({}, {}, {})
        results,counts,seen=rec.filter_rows([b,a],refs,{}, {},day)
        self.assertEqual(len(results),1)
        self.assertEqual(counts["new_signal"],1)
        self.assertEqual(rec.filter_rows([a,b],refs,{},{"seen":seen},day)[1]["new_signal"],0)
        c=dict(ledger.identity(a))
        self.assertFalse(rec.filter_rows([a],refs,{"C":c},{},day)[0])
        self.assertTrue(rec.filter_rows([a],refs,{"C":dict(c,pmid="13")},{},day)[0][0]["review"])


if __name__=="__main__":
    unittest.main()
