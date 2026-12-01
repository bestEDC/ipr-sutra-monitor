"""When the daily run may publish, and whether a slot has work to do.

HubSpot's RSS email fetches the feed at 05:45 US/Eastern and mails the item if its guid is new.
Each mail date D has one publish window:

    opens   01:00 UTC on D           (21:00 AST the evening before; Puerto Rico has no DST)
    closes  05:30 US/Eastern on D    (15 min before the fetch: 09:30 UTC in summer, 10:30 in winter)

GitHub starts scheduled workflows hours late (5 h in October 2026, 8-12+ h by late November), so
a single nightly slot kept landing after the window and nothing was mailed. The workflow now has a
slot every hour; this module lets the first slot inside the window run and tells the rest to exit.
The window follows HubSpot's clock, so the US clock change no longer shortens it.

    python3 -m sutra.window --state state.json [--force]     # prints go=, mail_date=, missed=, reason=

Standard library only: the workflow's gate job calls it before anything is installed.
"""
import argparse
import json
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

HUBSPOT_TZ = ZoneInfo("America/New_York")
FETCH_AT = time(5, 45)                    # HubSpot RSS email schedule, US/Eastern
PUBLISH_MARGIN = timedelta(minutes=15)    # the run itself + GitHub Pages deploy
OPEN_AT_UTC = time(1, 0)                  # 21:00 AST the evening before
FETCH_SETTLE = timedelta(minutes=30)      # HubSpot may read the feed a little after 05:45


def fetch_time(mail_date):
    """When HubSpot reads the feed on mail_date (aware, UTC)."""
    return datetime.combine(mail_date, FETCH_AT, HUBSPOT_TZ).astimezone(timezone.utc)


def opens(mail_date):
    return datetime.combine(mail_date, OPEN_AT_UTC, timezone.utc)


def cutoff(mail_date):
    """Last moment a run may start and still be mailed on mail_date."""
    return fetch_time(mail_date) - PUBLISH_MARGIN


def next_mail_date(now):
    """The morning a feed built at `now` gets mailed."""
    d = now.astimezone(timezone.utc).date()
    return d if now < cutoff(d) else d + timedelta(days=1)


def closed_reason(now):
    """None while the window for today's mail date is open, else why it is not."""
    d = now.astimezone(timezone.utc).date()
    if now < opens(d):
        return f"{now:%H:%M} UTC is before the window opens at {opens(d):%H:%M} UTC"
    if now >= cutoff(d):
        return f"{now:%H:%M} UTC is past the {cutoff(d):%H:%M} UTC cutoff for {d.isoformat()}"
    return None


def near_fetch(now):
    """True from the cutoff until HubSpot has surely read the feed. Replacing the feed item in
    this stretch could swap out an alert that is about to be mailed."""
    d = now.astimezone(timezone.utc).date()
    return cutoff(d) <= now < fetch_time(d) + FETCH_SETTLE


def missed_day(now, last_mail_date):
    """Today's date (ISO) when its window has closed and no run completed for it, else ''."""
    d = now.astimezone(timezone.utc).date()
    if now >= cutoff(d) and (last_mail_date or "") < d.isoformat():
        return d.isoformat()
    return ""


def decide(now, last_mail_date, force=False):
    """What a workflow slot starting at `now` should do. last_mail_date: state['last_run']['mail_date']."""
    target = next_mail_date(now).isoformat()
    why = closed_reason(now)
    if force:
        go, reason = True, "forced run"
    elif why:
        go, reason = False, why
    elif last_mail_date == target:
        go, reason = False, f"the run for {target} is already done"
    else:
        go, reason = True, f"window open for {target} until {cutoff(next_mail_date(now)):%H:%M} UTC"
    return {"go": "true" if go else "false", "mail_date": target,
            "missed": missed_day(now, last_mail_date), "reason": reason}


def main():
    ap = argparse.ArgumentParser(description="Should the daily alert run now?")
    ap.add_argument("--state", required=True, help="state.json (for last_run)")
    ap.add_argument("--force", action="store_true", help="run regardless of the window")
    ap.add_argument("--now", help="pretend it is this UTC time (ISO 8601), for tests")
    args = ap.parse_args()
    now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(timezone.utc)
    with open(args.state) as f:
        last = (json.load(f).get("last_run") or {}).get("mail_date", "")
    for k, v in decide(now, last, args.force).items():
        print(f"{k}={v}")


if __name__ == "__main__":
    main()
