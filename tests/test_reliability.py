import io
import json
import os
import sys
import tempfile
import types
import unittest
import urllib.error
from datetime import datetime, timezone, date
from pathlib import Path
from unittest.mock import patch, MagicMock

# Unit tests isolate network; actual feedparser is installed in Actions.
try:
    import feedparser
except ImportError:
    sys.modules["feedparser"] = types.SimpleNamespace(parse=lambda *a, **kw: None)

import tracker_core as core
import top5_tracker as top5
import journal_tracker, huang, tan

class ConfigTests(unittest.TestCase):
    def test_economic_journal_uses_crossref(self):
        for module in (journal_tracker, huang, tan):
            self.assertNotIn("The Economic Journal", dict(module.JOURNALS))
            self.assertEqual(dict(module.CROSSREF_JOURNALS)["The Economic Journal"], "0013-0133")

class IssueTests(unittest.TestCase):
    def test_old_issue_does_not_regress(self):
        payload = {"AER": {"volume": "116", "issue": "11", "articles": [{"doi":"10.1/x"}]}}
        sections, _, state = top5.select_issue_sections(payload, set(), {"AER":"116/12"})
        self.assertEqual(sections, {})
        self.assertEqual(state["AER"], "116/12")

    def test_official_success_suppresses_fallback_error(self):
        issue = {"volume":"93","issue":"6","articles":[{"doi":"10.1/test"}]}
        with patch.object(top5, "_parse_aer_current_issue", return_value=issue), \
             patch.object(top5, "_parse_oup_issue_page", return_value=issue), \
             patch.object(top5, "_resolve_restud_latest_issue_url", return_value="https://example.com"), \
             patch.object(top5, "_fetch_top5_latest_issues_crossref", return_value=({},{})) as fallback:
            data, errors = top5.fetch_top5_latest_issues()
            self.assertIn("The Review of Economic Studies", data)
            self.assertNotIn("The Review of Economic Studies", errors)
            self.assertEqual(set(fallback.call_args.args[0]), {"Journal of Political Economy","Econometrica"})

class FetchTests(unittest.TestCase):
    def test_network_client_retries_and_memoizes(self):
        import http_client
        client = http_client.RequestClient(interval=1.2)
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"message": {"items": []}}'
        response.__enter__.return_value.headers = {}
        err = urllib.error.HTTPError('https://api.crossref.org',429,'limit',{'Retry-After':'2'},None)
        urls=[]
        def opener(req, timeout):
            urls.append(req.full_url)
            if len(urls)==1: raise err
            return response
        with patch.object(http_client.urllib.request,"urlopen",side_effect=opener), \
             patch.object(http_client.time,"sleep") as sleep, \
             patch.dict(os.environ,{"CROSSREF_MAILTO":"maintainer@example.org"},clear=False):
            url="https://api.crossref.org/journals/0034-6535/works?rows=1"
            self.assertEqual(client.crossref_json(url), {"message":{"items":[]}})
            client.crossref_json(url)
            self.assertEqual(len(urls),2)
            self.assertIn("mailto=maintainer%40example.org",urls[0])
            self.assertTrue(any(c.args[0]>=2 for c in sleep.call_args_list))

    def test_rss_http_error_is_not_empty_success(self):
        import http_client
        client=http_client.RequestClient()
        error=urllib.error.HTTPError('https://example.org/feed',403,'forbidden',{},None)
        with patch.object(http_client.urllib.request,"urlopen",side_effect=error):
            with self.assertRaises(urllib.error.HTTPError):
                client.rss("https://example.org/feed")

    def test_valid_rss_cached_and_parsed(self):
        import http_client
        import feedparser
        if not getattr(feedparser,"__version__",""):
            self.skipTest("feedparser not installed in isolated unit-test environment")
        client = http_client.RequestClient()
        xml = b'<?xml version="1.0"?><rss version="2.0"><channel><title>Test</title><link>https://example.org</link><description>Test</description><item><title>Paper</title><link>https://example.org/paper</link></item></channel></rss>'
        response = MagicMock()
        response.__enter__.return_value.read.return_value = xml
        response.__enter__.return_value.headers = {"Content-Type":"application/rss+xml"}
        with patch.object(http_client.urllib.request,"urlopen",return_value=response) as opened:
            self.assertEqual(client.rss("https://example.org/feed").entries[0].title,"Paper")
            self.assertEqual(client.rss("https://example.org/feed").entries[0].title,"Paper")
            self.assertEqual(opened.call_count,1)

    def test_pagination_collects_all_results(self):
        import http_client
        client = http_client.RequestClient()
        with patch.object(client,"crossref_json",side_effect=[
            {"message":{"items":[{"DOI":"10.1000/a"},{"DOI":"10.1000/b"}],"next-cursor":"next","total-results":3}},
            {"message":{"items":[{"DOI":"10.1000/c"}],"next-cursor":"next","total-results":3}},
        ]):
            self.assertEqual([x["DOI"] for x in client.crossref_items("0034-6535",{"filter":"type:journal-article"},rows=2)],["10.1000/a","10.1000/b","10.1000/c"])

    def test_cursor_pagination_omits_incompatible_server_sort(self):
        import http_client
        from urllib.parse import parse_qs, urlsplit
        client = http_client.RequestClient()
        old = {"DOI":"10.1000/old","published":{"date-parts":[[2026,1,1]]}}
        new = {"DOI":"10.1000/new","published":{"date-parts":[[2026,12,1]]}}
        def fetch(url):
            params = parse_qs(urlsplit(url).query)
            self.assertNotIn("sort", params)
            self.assertNotIn("order", params)
            self.assertEqual(params["cursor"], ["*"])
            return {"message":{"items":[old,new]}}
        with patch.object(client,"crossref_json",side_effect=fetch):
            result = client.crossref_items("0034-6535",{
                "filter":"type:journal-article","sort":"published","order":"desc"
            })
        self.assertEqual([item["DOI"] for item in result],["10.1000/new","10.1000/old"])

class StateTests(unittest.TestCase):
    def test_monitor_counts_once_per_scheduled_week_and_recovery(self):
        import source_health
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"health.json"
            mon=source_health.SourceMonitor(path,now=datetime(2026,12,14,tzinfo=timezone.utc),scheduled=True)
            mon.record("recent:REStat","crossref",error="429")
            mon.record("recent:REStat","crossref",error="429")
            self.assertEqual(mon.records["recent:REStat"]["consecutive_failed_weeks"],1)
            mon.save()
            manual=source_health.SourceMonitor(path,now=datetime(2026,12,17,tzinfo=timezone.utc),scheduled=False)
            manual.record("recent:REStat","crossref",error="429");manual.save()
            second=source_health.SourceMonitor(path,now=datetime(2026,12,21,tzinfo=timezone.utc),scheduled=True)
            second.record("recent:REStat","crossref",error="429")
            self.assertEqual(second.records["recent:REStat"]["consecutive_failed_weeks"],2)
            self.assertIn("recent:REStat",second.alerts())
            second.record("recent:REStat","crossref",observed_date="2026-12-20")
            self.assertEqual(second.records["recent:REStat"]["consecutive_failed_weeks"],0)

    def test_backfill_window_expands_after_success_gap(self):
        import source_health
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"health.json"
            path.write_text(json.dumps({"recent:REStat":{"last_success_utc":"2026-10-26T00:00:00Z"}}))
            mon=source_health.SourceMonitor(path,now=datetime(2026,12,28,tzinfo=timezone.utc),scheduled=True)
            self.assertEqual(mon.from_date("recent:REStat"),"2026-10-19")

    def test_online_date_precedes_print(self):
        self.assertEqual(core.crossref_date({"published-online":{"date-parts":[[2026,12,22]]},"published":{"date-parts":[[2027,1]]}}),"2026-12-22")

    def test_successful_send_precedes_cache_write(self):
        cfg=core.TrackerConfig("test",date(2026,1,1),"EMAIL_RECIPIENT",[],[])
        item={"uid":"10.1000/x","title":"New","abstract":"a","link":"https://doi.org/10.1000/x"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(core,"STATE_DIR",Path(tmp)), \
             patch.object(core,"DIGEST_DIR",Path(tmp)), patch.object(core,"fetch_rss",return_value=({},{})), \
             patch.object(core,"fetch_crossref",return_value=({"Example":[item]},{})), \
             patch.object(core,"enrich_abstracts"),patch.object(core,"send_email",side_effect=RuntimeError("SMTP down")), \
             patch.object(core,"fetch_new_issues",return_value=({},set(),{})),patch.object(sys,"argv",["tracker"]):
            with self.assertRaisesRegex(RuntimeError,"SMTP down"):
                core.run_tracker(cfg,{}, {}, {})
            self.assertFalse(core._seen_file(cfg).exists())

if __name__=="__main__":
    unittest.main()
