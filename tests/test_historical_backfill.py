import json
import tempfile
import unittest
from pathlib import Path
from datetime import date
from unittest.mock import patch

import historical_backfill as backfill
import tracker_core as core


def article(doi, title="Paper"):
    return {"uid": doi, "doi": doi, "title": title, "link": "https://doi.org/"+doi,
            "abstract": "", "authors": "Author", "date": "2026-12-01"}


def issue(number, doi):
    return {"volume": "93", "issue": str(number), "articles": [article(doi)]}


class BackfillTests(unittest.TestCase):
    def config(self):
        return core.TrackerConfig("test", date(2026, 3, 30), "EMAIL_RECIPIENT", [],
                                  [(backfill.RESTUD, "0034-6527")])

    def test_doi_dedupe(self):
        seen = {"https://doi.org/10.1000/old"}
        new = article("10.1000/new")
        dup = dict(new, uid="https://doi.org/10.1000/NEW")
        result = backfill.dedupe_articles({"A": [article("10.1000/old"),new], "B": [dup]}, seen)
        self.assertEqual(result, {"A":[new]})

    def test_historical_issue_recovery_preserves_current_state(self):
        cfg = self.config()
        history = {"93/4": issue(4,"10.1000/a"), "93/5": issue(5,"10.1000/b"), "93/6": issue(6,"10.1000/c")}
        with patch.object(core,"load_seen",return_value={"10.1000/b"}), \
             patch.object(core,"load_issue_state",return_value={backfill.RESTUD:"93/6"}), \
             patch.object(core,"fetch_rss",return_value=({},{})), \
             patch.object(core,"fetch_crossref",return_value=({},{})):
            _, articles, sections, seen, updated = backfill.prepare(
                cfg, {backfill.RESTUD:[article("10.1000/d")]}, {backfill.RESTUD:history["93/6"]}, history)
        self.assertEqual(set(seen), {"10.1000/a","10.1000/c"})
        self.assertEqual(updated[backfill.RESTUD],"93/6")
        self.assertEqual(len(sections),2)
        self.assertEqual(len(articles[backfill.RESTUD]),1)

    def test_supplement_explanation_and_separate_archive_and_cache(self):
        cfg = self.config()
        recent = article("10.1000/new")
        prepared = ({"old"},{backfill.RESTUD:[recent]}, {}, set(), {})
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(core,"STATE_DIR",Path(tmp)), \
             patch.object(core,"DIGEST_DIR",Path(tmp)), \
             patch.object(core,"enrich_abstracts"), \
             patch.object(core,"send_email") as send:
            weekly = Path(tmp)/"test"/"2026-Q4"/"2026-12-28.html"
            weekly.parent.mkdir(parents=True)
            weekly.write_text("weekly")
            result = backfill.deliver(cfg,prepared,[])
            self.assertEqual(result,{"status":"sent","new_articles":1,"issues":0})
            _, body, subject = send.call_args.args
            self.assertIn("历史补发", subject)
            self.assertIn("此前部分期刊", body)
            self.assertIn("不计入常规周报期号", body)
            self.assertIn("Journal Digest Supplement</h1>", body)
            self.assertEqual(weekly.read_text(),"weekly")
            self.assertTrue((weekly.parent/"2026-12-28-supplement.html").exists())
            self.assertIn("10.1000/new",json.loads((Path(tmp)/"seen_test.json").read_text()))

    def test_send_failure_never_marks_seen(self):
        cfg = self.config()
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(core,"STATE_DIR",Path(tmp)), \
             patch.object(core,"DIGEST_DIR",Path(tmp)), \
             patch.object(core,"enrich_abstracts"), \
             patch.object(core,"send_email",side_effect=RuntimeError("SMTP failed")):
            with self.assertRaisesRegex(RuntimeError,"SMTP failed"):
                backfill.deliver(cfg,(set(),{backfill.RESTUD:[article("10.1000/new")]},{},set(),{}),[])
            self.assertFalse((Path(tmp)/"seen_test.json").exists())

    def test_completed_checkpoint_skips_fetch_and_mail(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(core,"STATE_DIR",Path(tmp)), \
             patch.object(backfill.top5_tracker,"fetch_top5_recent_articles") as fetch:
            p=Path(tmp)/f"backfill_{backfill.RUN_ID}.json"
            p.write_text(json.dumps({name:{"status":"sent"} for name in backfill.PRESETS}))
            backfill.main()
            fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
