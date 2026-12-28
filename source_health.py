"""One status per source and function, shared across recipient presets."""
import json
from datetime import datetime, timedelta, timezone, date
from pathlib import Path


class SourceMonitor:
    def __init__(self, path, *, now=None, scheduled=False, read_only=False, audit=False):
        self.path = Path(path)
        self.now = now or datetime.now(timezone.utc)
        self.scheduled = scheduled
        self.read_only = read_only
        self.audit = audit
        self.records = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.initial = {k: dict(v) for k,v in self.records.items()}
        self.attempted = set()
        self.recovered = set()

    @property
    def week(self):
        return (self.now.date() - timedelta(days=self.now.weekday())).isoformat()

    def from_date(self, key):
        # Freeze the query window for all consumers during this run, even after a successful fetch.
        cutoff = self.now.date() - timedelta(days=21)
        last = self.initial.get(key, {}).get("last_success_utc")
        if last:
            cutoff = min(cutoff, date.fromisoformat(last[:10]) - timedelta(days=7))
        else:
            first = self.initial.get(key, {}).get("first_attempt_utc")
            if first:
                cutoff = min(cutoff, date.fromisoformat(first[:10]) - timedelta(days=21))
        pending = self.initial.get(key, {}).get("pending_delivery_from")
        if pending:
            cutoff = min(cutoff, date.fromisoformat(pending))
        if self.audit:
            # Historical catch-up is preview-only until approved by the owner.
            audit_dates = {
                "The Economic Journal": date(2026,3,30),
                "The Review of Economics and Statistics": date(2026,10,17),
                "American Economic Journal: Applied Economics": date(2026,10,2),
            }
            cutoff = min(cutoff, audit_dates.get(key.removeprefix("recent:"), date(2026,11,1)))
        return cutoff.isoformat()

    def record(self, key, source, *, error=None, observed_date="", count=None, primary_error=""):
        record = self.records.setdefault(key, {})
        stamp = self.now.strftime("%Y-%m-%dT%H:%M:%SZ")
        record.update(source=source, last_attempt_utc=stamp)
        record.setdefault("first_attempt_utc",stamp)
        self.attempted.add(key)
        if error is None:
            if record.get("consecutive_failed_weeks", 0) >= 2:
                self.recovered.add(key)
            record.update(status="success", last_success_utc=stamp,
                          last_error="", consecutive_failed_weeks=0)
            if count is not None:
                record["records_returned"] = count
            if observed_date and observed_date > record.get("latest_observed_date", ""):
                record["latest_observed_date"] = observed_date
                record["last_content_change_utc"] = stamp
                record.pop("stale_notified",None)
            record.setdefault("first_success_utc", stamp)
            if primary_error:
                # A finite RSS feed may not cover the full backlog; retry the primary window later.
                record["primary_error"] = str(primary_error)
                record["pending_delivery_from"] = self.from_date(key)
            else:
                record.pop("primary_error", None)
        else:
            record.update(status="failed", last_error=str(error))
            if self.scheduled and record.get("last_failed_week") != self.week:
                record["consecutive_failed_weeks"] = record.get("consecutive_failed_weeks", 0) + 1
                record["last_failed_week"] = self.week
            record.setdefault("consecutive_failed_weeks", 0)

    def alerts(self):
        if self.read_only or not self.scheduled:
            return {}
        return {k: v for k,v in self.records.items()
                if k in self.attempted and v.get("status")=="failed"
                and v.get("consecutive_failed_weeks",0)>=2
                and v.get("last_alert_week")!=self.week}

    def mark_alerted(self, keys):
        for key in keys:
            self.records[key]["last_alert_week"] = self.week

    def delivery_result(self, success, *, all_enabled=True):
        for key in self.attempted:
            if not key.startswith("recent:"):
                continue
            record = self.records[key]
            if not success:
                record["pending_delivery_from"] = self.from_date(key)
            elif all_enabled and record.get("status") == "success" and not record.get("primary_error"):
                record.pop("pending_delivery_from", None)

    def stale(self):
        # A successful response with no content changes is not an HTTP failure.
        return {key: value for key,value in self.records.items()
                if key in self.attempted and key.startswith("recent:")
                and value.get("status") == "success"
                and (stamp := value.get("last_content_change_utc") or value.get("first_success_utc"))
                and (self.now.date()-date.fromisoformat(stamp[:10])).days >= 45
                and not value.get("stale_notified")}

    def mark_stale_alerted(self, keys):
        for key in keys:
            self.records[key]["stale_notified"] = True

    def save(self):
        if self.read_only:
            return
        self.path.parent.mkdir(parents=True,exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.records,indent=2,ensure_ascii=False)+"\n")
        temp.replace(self.path)


MONITOR = None

def configure(path, **kw):
    global MONITOR
    MONITOR = SourceMonitor(path, **kw)
    return MONITOR

def cutoff(journal):
    if MONITOR is not None:
        return MONITOR.from_date("recent:"+journal)
    return (datetime.now(timezone.utc).date()-timedelta(days=21)).isoformat()

def record(key, source, **kw):
    if MONITOR is not None:
        MONITOR.record(key, source, **kw)
