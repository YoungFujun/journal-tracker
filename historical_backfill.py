"""One-time historical supplement for the coverage gaps confirmed on 2026-12-28."""
import html
import importlib
import json
import socket
from datetime import datetime, timezone

import source_health
import top5_tracker
import tracker_core as core

socket.setdefaulttimeout(30)
RUN_ID = "2026-12-28"
PRESETS = ("journal_tracker", "xu", "huang", "tan", "yin")
RESTUD = "The Review of Economic Studies"


def article_doi(article):
    return (article.get("doi") or core._extract_doi(article.get("uid", ""))
            or core._extract_doi(article.get("link", ""))).lower()


def dedupe_articles(articles, seen):
    """Filter against delivery history and across all sources in this supplement."""
    uids = {s.lower() for s in seen}
    dois = top5_tracker._extract_seen_dois(seen)
    result = {}
    for name, items in articles.items():
        for item in items:
            uid = item.get("uid") or item.get("link", "")
            doi = article_doi(item)
            if not uid or uid.lower() in uids or (doi and doi in dois):
                continue
            result.setdefault(name, []).append(dict(item, uid=uid))
            uids.add(uid.lower())
            if doi:
                dois.add(doi)
    return result


def prepare(cfg, shared, latest, history):
    seen = core.load_seen(cfg)
    allowed = {name for name, _ in cfg.journals + cfg.crossref_journals}
    rss, _ = core.fetch_rss(cfg, seen, exclude_names=top5_tracker.TOP5_JOURNAL_NAMES)
    crossref, _ = core.fetch_crossref(cfg, seen, exclude_names=top5_tracker.TOP5_JOURNAL_NAMES)
    articles = dedupe_articles({**rss, **crossref, **{k: v for k,v in shared.items() if k in allowed}}, seen)
    recent = {item["uid"] for items in articles.values() for item in items}
    recent |= {article_doi(item) for items in articles.values() for item in items if article_doi(item)}
    covered = seen | recent
    updated = core.load_issue_state(cfg)
    sections = {}
    new_issue_seen = set()
    payloads = [(name, info) for name, info in latest.items() if name != RESTUD]
    if RESTUD in allowed:
        ordered = sorted(history.values(), key=lambda i: top5_tracker._safe_issue_sort_key(i["volume"], i["issue"]))
        payloads.extend((RESTUD, info) for info in ordered)
        latest_restud = latest.get(RESTUD)
        if latest_restud and not any((i["volume"], i["issue"]) == (latest_restud["volume"], latest_restud["issue"]) for i in ordered):
            payloads.append((RESTUD, latest_restud))
    for name, info in payloads:
        if name not in allowed:
            continue
        key = f'{info["volume"]}/{info["issue"]}'
        selected, added, next_state = top5_tracker.select_issue_sections(
            {name: info}, covered | new_issue_seen, updated, allowed_names=allowed)
        if name == RESTUD and not selected:
            # A later issue may already be recorded; recover unseen older DOI records without regressing state.
            historical, unseen, _ = top5_tracker.select_issue_sections(
                {name: info}, covered | new_issue_seen, {}, allowed_names=allowed)
            if unseen:
                selected, added, next_state = historical, unseen, updated
        if selected:
            sections[f"{name} — {key}"] = selected[name]
            new_issue_seen |= added
            updated = next_state
    return seen, articles, sections, new_issue_seen, updated


def render(cfg, articles, sections, unavailable):
    note = (
        "说明：此前部分期刊的数据源接口出现限流、访问异常或迁移，导致部分文章和正式卷期未能及时推送。"
        "本邮件为修复后的历史补发，尚未推送的文章列为新内容；卷期目录中已推送或本邮件正文已列出的文章以灰色标记。"
        "本次补发不计入常规周报期号。"
    )
    if unavailable:
        note += " 本次仍有少量数据源暂时无法访问，将在恢复后继续核查。"
    body = core.build_html(articles, f"Historical supplement · {RUN_ID}",
                           extra_filter=cfg.extra_abstract_filter, issue_sections=sections)
    opening = '<p style="margin:18px 0 0 0; font-size:15px; color:#374151; line-height:1.65;">'+html.escape(note)+'</p>'
    # Keep the ordinary weekly rendering intact; change only this supplement's header and issue legends.
    anchor = '<p style="margin:18px 0 0 0; font-size:15px; color:#374151; line-height:1.55;">Abstracts'
    if anchor not in body:
        raise ValueError("Digest header changed; cannot safely insert supplement explanation.")
    body = body.replace(anchor, opening + "\n      " + anchor, 1)
    body = body.replace("Journal Weekly Digest</h1>", "Journal Digest Supplement</h1>", 1)
    body = body.replace("Latest Issue Digest</h2>", "Historical Issue Digest</h2>", 1)
    body = body.replace("The following journals published a new issue. Articles marked ● are new to this digest;\n        articles marked ○ appeared in an earlier weekly digest.",
                        "The following issue directories are included for historical coverage. Grey entries were delivered previously or listed above.")
    body = body.replace("Appeared in a previous digest", "Previously delivered or listed above")
    if sections:
        n = len(sections)
        body = body.replace(f"{n} journal{'s' if n != 1 else ''} published a new issue", f"{n} historical issue directories", 1)
    return body


def archive(cfg, body, subject):
    folder = core.DIGEST_DIR / cfg.script_name / "2026-Q4"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{RUN_ID}-supplement.html"
    if path.exists():
        stem = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H%M%S")
        path = folder / f"{RUN_ID}-supplement-{stem}.html"
    path.write_text(f"<!-- subject: {html.escape(subject)} -->\n{body}", encoding="utf-8")
    return path


def deliver(cfg, prepared, unavailable):
    seen, articles, sections, issue_seen, issue_state = prepared
    n_recent = sum(len(items) for items in articles.values())
    total = n_recent + len(issue_seen)
    if not total and not sections:
        print(f"Supplement {cfg.script_name}: no unseen content")
        return {"status": "no_content", "new_articles": 0, "issues": 0}
    core.enrich_abstracts(articles, cfg.extra_abstract_filter)
    body = render(cfg, articles, sections, unavailable)
    subject = f"历史补发 · Journal Digest Supplement · {total} new articles — {RUN_ID}"
    core.send_email(cfg, body, subject)
    # Advance delivery history only after SMTP acknowledges delivery.
    for items in articles.values():
        for item in items:
            seen.add(item["uid"])
            if article_doi(item):
                seen.add(article_doi(item))
    core.save_seen(cfg, seen | issue_seen)
    core.save_issue_state(cfg, issue_state)
    archive(cfg, body, subject)
    core.update_journal_watermarks(cfg, articles)
    print(f"Supplement {cfg.script_name}: {total} unseen articles, {len(sections)} issue sections sent")
    return {"status": "sent", "new_articles": total, "issues": len(sections)}


def main():
    checkpoint_path = core.STATE_DIR / f"backfill_{RUN_ID}.json"
    checkpoint = json.loads(checkpoint_path.read_text()) if checkpoint_path.exists() else {}
    remaining = [p for p in PRESETS if checkpoint.get(p, {}).get("status") not in ("sent", "no_content")]
    if not remaining:
        print("Historical supplement already completed; nothing to send.")
        return
    monitor = source_health.configure(core.STATE_DIR/"source_health.json", audit=True)
    shared, _ = top5_tracker.fetch_top5_recent_articles()
    latest, _ = top5_tracker.fetch_top5_latest_issues()
    history, _ = top5_tracker.audit_restud_issues()
    prepared = []
    for name in remaining:
        cfg = importlib.import_module(name).CONFIG
        prepared.append((cfg, prepare(cfg, shared, latest, history)))
    failures = [k for k in monitor.attempted
                if monitor.records[k].get("source") == "crossref" and monitor.records[k].get("status") != "success"]
    missing = sorted({"93/4", "93/5", "93/6"} - set(history))
    if failures or missing:
        raise SystemExit(f"Supplement not sent: Crossref failures {failures}; missing REStud issues {missing}")
    unavailable = sorted(k for k in monitor.attempted if monitor.records[k].get("status") != "success")
    print("Remaining RSS or other source failures:", unavailable)
    failed_presets = []
    for cfg, payload in prepared:
        try:
            checkpoint[cfg.script_name] = deliver(cfg, payload, unavailable)
            checkpoint_path.write_text(json.dumps(checkpoint, indent=2, ensure_ascii=False)+"\n")
        except Exception as exc:
            failed_presets.append(cfg.script_name)
            print(f"Supplement {cfg.script_name}: delivery failed: {type(exc).__name__}")
    monitor.delivery_result(not failed_presets, all_enabled=len(remaining)==len(PRESETS))
    for key in unavailable:
        if key.startswith("recent:"):
            monitor.records[key]["pending_delivery_from"] = monitor.from_date(key)
    monitor.save()
    if failed_presets:
        raise SystemExit(f"Supplement failed for {failed_presets}; successful recipient state is retained.")


if __name__ == "__main__":
    main()
