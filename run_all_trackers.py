import json
import os
import socket
import sys

import source_health
import top5_tracker
import tracker_core

socket.setdefaulttimeout(30)


def _env_flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def main():
    audit = "--audit" in sys.argv
    read_only = audit or "--test" in sys.argv or "--preview" in sys.argv
    scheduled = os.environ.get("GITHUB_EVENT_NAME") == "schedule" and not read_only
    monitor = source_health.configure(tracker_core.STATE_DIR/"source_health.json",
                                      scheduled=scheduled, read_only=read_only, audit=audit)
    runners = [
        ("RUN_MAIN", "journal_tracker"),
        ("RUN_XU", "xu"),
        ("RUN_HUANG", "huang"),
        ("RUN_TAN", "tan"),
        ("RUN_YIN", "yin"),
    ]
    enabled = [module for flag,module in runners if _env_flag(flag,True)]
    failures = []
    completed = False
    try:
        print("=== Shared Top 5 fetch ===")
        shared_top5_articles, shared_top5_article_errors = top5_tracker.fetch_top5_recent_articles()
        shared_top5_issues, shared_top5_issue_errors = top5_tracker.fetch_top5_latest_issues()
        print(f"Top 5 recent article journals: {len(shared_top5_articles)}; Top 5 issue journals: {len(shared_top5_issues)}")
        if shared_top5_article_errors:
            print(f"Top 5 article fetch errors: {shared_top5_article_errors}")
        if shared_top5_issue_errors:
            print(f"Top 5 issue fetch errors: {shared_top5_issue_errors}")

        for module_name in enabled:
            try:
                print(f"=== Run {module_name} ===")
                module = __import__(module_name)
                module.main(shared_top5_articles=shared_top5_articles,
                            shared_top5_article_errors=shared_top5_article_errors,
                            shared_top5_issues=shared_top5_issues)
            except Exception as exc:
                # Do not prevent delivery to other subscribers or lose their committed state.
                failures.append(module_name)
                print(f"ERROR: {module_name} failed: {type(exc).__name__}: {exc}")

        if audit:
            out = tracker_core.AUDIT_DIR
            out.mkdir(exist_ok=True)
            issues, errors = top5_tracker.audit_restud_issues()
            # Mark records against main subscription's sent DOI cache as a preview.
            import journal_tracker
            seen = tracker_core.load_seen(journal_tracker.CONFIG)
            seen_dois = top5_tracker._extract_seen_dois(seen)
            sections = {}
            for key, info in issues.items():
                articles = [dict(a,previously_sent=bool(a.get("doi") and a["doi"].lower() in seen_dois)) for a in info["articles"]]
                sections["The Review of Economic Studies — "+key] = dict(info,articles=articles)
            (out/"restud_issues.html").write_text(
                tracker_core.build_html({}, "REStud historical issue audit", issue_sections=sections),encoding="utf-8")
            (out/"restud_issues.json").write_text(json.dumps({
                "issues": {key:len(info["articles"]) for key,info in issues.items()}, "errors":errors
            },indent=2,ensure_ascii=False),encoding="utf-8")
            (out/"source_report.json").write_text(json.dumps({
                "sources": {key:monitor.records[key] for key in sorted(monitor.attempted)},
                "tracker_errors":failures,
                "issue_errors":shared_top5_issue_errors,
            },indent=2,ensure_ascii=False),encoding="utf-8")
            print("REStud historical issues:", {key:len(info["articles"]) for key,info in issues.items()})
            if errors:
                print("REStud historical issue errors:", errors)
            print("Audit sources:", {key: monitor.records[key].get("status") for key in sorted(monitor.attempted)})
            print("Audit completed (no mail, no state writes).")
        completed = True
    finally:
        if not read_only:
            monitor.delivery_result(completed and not failures, all_enabled=len(enabled)==len(runners))
            monitor.save()  # persist fetch health even if alert delivery is temporarily unavailable
            alerts = monitor.alerts()
            stale = monitor.stale() if scheduled else {}
            recovered = monitor.recovered if scheduled else ()
            if tracker_core.send_source_alert(alerts,recovered,stale):
                monitor.mark_alerted(alerts)
                monitor.mark_stale_alerted(stale)
                monitor.save()

    if failures:
        raise SystemExit(f"Tracker failures: {', '.join(failures)}")


if __name__ == "__main__":
    main()
