import json
import sys
import types
import tempfile
import unittest
from datetime import datetime, timezone, date
from pathlib import Path
from unittest.mock import patch
try:
    import feedparser
except ImportError:
    sys.modules["feedparser"] = types.SimpleNamespace(parse=lambda *a, **kw: None)
import source_health
import tracker_core as core
import run_all_trackers as entry

class OrchestrationTests(unittest.TestCase):
    def test_audit_uses_delivered_seen_and_never_writes_cache(self):
        cfg = core.TrackerConfig("test",date(2026,1,1),"EMAIL_RECIPIENT",[],[])
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            (directory/"seen_test.json").write_text('["old"]')
            with patch.object(core,"STATE_DIR",directory), patch.object(core,"DIGEST_DIR",directory), \
                 patch.object(core,"AUDIT_DIR",directory/"audit",create=True), \
                 patch.object(core,"fetch_rss",return_value=({},{})) as rss, \
                 patch.object(core,"fetch_crossref",return_value=({},{})), \
                 patch.object(core,"fetch_new_issues",return_value=({},set(),{})), \
                 patch.object(core,"send_email") as send, patch.object(sys,"argv",["tracker","--audit"]):
                core.run_tracker(cfg,{}, {}, {})
                self.assertEqual(rss.call_args.args[1],{"old"})
                send.assert_not_called()
                self.assertEqual((directory/"seen_test.json").read_text(),'["old"]')
                self.assertEqual(json.loads((directory/"audit"/"test.json").read_text())["new_count"],0)
                self.assertFalse((directory/"source_health.json").exists())

    def test_delivery_failure_preserves_expanded_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"health.json"
            key="recent:REStat"
            path.write_text(json.dumps({key:{"last_success_utc":"2026-10-26T00:00:00Z"}}))
            mon=source_health.SourceMonitor(path,now=datetime(2026,12,28,tzinfo=timezone.utc),scheduled=True)
            mon.record(key,"crossref")
            mon.delivery_result(False)
            mon.save()
            later=source_health.SourceMonitor(path,now=datetime(2027,1,4,tzinfo=timezone.utc),scheduled=True)
            self.assertEqual(later.from_date(key),"2026-10-19")

    def test_initial_failure_does_not_lose_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"health.json"
            key="recent:REStat"
            mon=source_health.SourceMonitor(path,now=datetime(2026,11,30,tzinfo=timezone.utc),scheduled=True)
            mon.record(key,"crossref",error="429")
            mon.save()
            later=source_health.SourceMonitor(path,now=datetime(2026,12,28,tzinfo=timezone.utc),scheduled=True)
            self.assertEqual(later.from_date(key),"2026-11-09")

    def test_stale_success_is_flagged_not_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"health.json"
            key="recent:EJ"
            path.write_text(json.dumps({key:{"first_success_utc":"2026-10-26T00:00:00Z","status":"success"}}))
            mon=source_health.SourceMonitor(path,now=datetime(2026,12,28,tzinfo=timezone.utc),scheduled=True)
            mon.record(key,"rss",count=0)
            self.assertIn(key,mon.stale())
            self.assertNotIn(key,mon.alerts())

if __name__=="__main__": unittest.main()
