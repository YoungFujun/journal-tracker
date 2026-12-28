import tempfile
import time
import unittest
from datetime import datetime, timezone, date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import http_client
import source_health
import tracker_core as core
import journal_tracker, huang, tan

NAME = "Journal of Population Economics"
KEY = "recent:" + NAME
ISSN = "1432-1475"
OLD = "10.1007/s00148-026-01228-1"
NEW = "10.1007/s00148-026-01231-6"


class JPopESourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.monitor = source_health.SourceMonitor(Path(self.tmp.name)/"health.json",
            now=datetime(2026,12,28,tzinfo=timezone.utc), scheduled=True)
        p = patch.object(source_health,"MONITOR",self.monitor)
        p.start()
        self.addCleanup(p.stop)
        self.cfg = core.TrackerConfig("jpope-test",date(2026,3,30),"EMAIL_RECIPIENT",[],[(NAME,ISSN)])

    def test_all_three_subscriptions_use_crossref_primary(self):
        for module in (journal_tracker, huang, tan):
            self.assertNotIn(NAME, dict(module.JOURNALS))
            self.assertEqual(dict(module.CROSSREF_JOURNALS)[NAME], ISSN)

    def test_crossref_primary_deduplicates_historical_rss_uid(self):
        items = [{"DOI": OLD, "title":["Old"], "published":{"date-parts":[[2026,12,11]]}},
                 {"DOI": NEW, "title":["New"], "published":{"date-parts":[[2026,12,23]]}}]
        with patch.object(http_client.CLIENT,"crossref_items",return_value=items) as cr, \
             patch.object(http_client.CLIENT,"rss") as rss:
            result, errors = core.fetch_crossref(self.cfg, {"https://link.springer.com/"+OLD})
        self.assertEqual(errors,{})
        self.assertEqual([a["doi"] for a in result[NAME]],[NEW])
        self.assertEqual(cr.call_args.args[0],ISSN)
        rss.assert_not_called()
        self.assertEqual(self.monitor.records[KEY]["source"],"crossref")

    def test_rss_fallback_deduplicates_doi_and_retains_backfill_window(self):
        entries = [{"id":"https://link.springer.com/"+d, "link":"https://link.springer.com/article/"+d,
                    "title": d, "published_parsed":time.strptime("2026-12-23","%Y-%m-%d")} for d in (OLD,NEW)]
        self.monitor.initial[KEY] = {"pending_delivery_from":"2026-11-01"}
        with patch.object(http_client.CLIENT,"crossref_items",side_effect=RuntimeError("429")), \
             patch.object(http_client.CLIENT,"rss",return_value=SimpleNamespace(entries=entries)):
            result,errors = core.fetch_crossref(self.cfg, {OLD})
        self.assertEqual(errors,{})
        self.assertEqual([a["doi"] for a in result[NAME]],[NEW])
        self.assertEqual(self.monitor.records[KEY]["source"],"rss")
        self.assertEqual(self.monitor.records[KEY]["status"],"success")
        self.assertIn("429",self.monitor.records[KEY]["primary_error"])
        self.monitor.delivery_result(True,all_enabled=True)
        self.assertEqual(self.monitor.records[KEY]["pending_delivery_from"],"2026-11-01")

    def test_both_sources_fail_once(self):
        with patch.object(http_client.CLIENT,"crossref_items",side_effect=RuntimeError("429")), \
             patch.object(http_client.CLIENT,"rss",side_effect=RuntimeError("503")):
            result,errors = core.fetch_crossref(self.cfg,set())
        self.assertEqual(result,{})
        self.assertIn("429",errors[NAME])
        self.assertIn("503",errors[NAME])
        self.assertEqual(self.monitor.records[KEY]["consecutive_failed_weeks"],1)

    def test_successful_primary_clears_backup_error_and_pending_after_delivery(self):
        self.monitor.records[KEY] = {"primary_error":"429","pending_delivery_from":"2026-11-01"}
        with patch.object(http_client.CLIENT,"crossref_items",return_value=[]), \
             patch.object(http_client.CLIENT,"rss") as rss:
            result, errors = core.fetch_crossref(self.cfg,set())
        self.assertEqual(result,{})
        self.assertEqual(errors,{})
        rss.assert_not_called()
        self.monitor.delivery_result(True,all_enabled=True)
        self.assertNotIn("primary_error",self.monitor.records[KEY])
        self.assertNotIn("pending_delivery_from",self.monitor.records[KEY])


if __name__ == "__main__":
    unittest.main()
