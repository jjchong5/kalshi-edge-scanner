"""
Weekly schedule with catch-up for machines that sleep.

A cron job on an always-on box just fires. On a laptop, the scheduled slot often passes while
the lid is closed, and a plain cron trigger silently skips it. On startup (or wake), compare the
last successful run with the most recent slot that should have fired; if the run is older,
schedule one catch-up a few minutes out, so it doesn't compete with login/update churn.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


@dataclass(frozen=True)
class WeeklySchedule:
    days: tuple[int, ...]          # 0 = Monday
    hour: int
    minute: int = 0
    tz: str = "America/New_York"

    @classmethod
    def parse(cls, days: str, hour: int, minute: int = 0, tz: str = "America/New_York"):
        """days: comma-separated, e.g. "mon" or "mon,thu"."""
        parsed = []
        for d in days.split(","):
            key = d.strip().lower()[:3]
            if key not in DAYS:
                raise ValueError(f"unknown day {d!r}")
            parsed.append(DAYS[key])
        if not (0 <= hour < 24 and 0 <= minute < 60):
            raise ValueError("hour/minute out of range")
        return cls(tuple(sorted(set(parsed))), hour, minute, tz)

    def most_recent_slot(self, now: datetime) -> datetime:
        """The latest slot at or before `now`, in the schedule's timezone.

        Built from the local calendar date, so a 07:00 slot stays 07:00 local across DST
        changes instead of drifting by an hour.
        """
        zone = ZoneInfo(self.tz)
        local_now = now.astimezone(zone)
        candidates = []
        for day in self.days:
            days_back = (local_now.weekday() - day) % 7
            date = (local_now - timedelta(days=days_back)).date()
            slot = datetime(date.year, date.month, date.day, self.hour, self.minute, tzinfo=zone)
            if slot > local_now:
                slot = datetime.combine(date - timedelta(days=7), slot.timetz())
            candidates.append(slot)
        return max(candidates)

    def catchup_needed(self, last_run: datetime | None, now: datetime) -> bool:
        """True if a slot has passed since the last successful run.

        Never-run returns False: a fresh install shouldn't fire a full run on first launch.
        Naive timestamps are treated as UTC.
        """
        if last_run is None:
            return False
        if last_run.tzinfo is None:
            last_run = last_run.replace(tzinfo=ZoneInfo("UTC"))
        return last_run < self.most_recent_slot(now)

    def catchup_time(self, last_run: datetime | None, now: datetime,
                     delay_minutes: int) -> datetime | None:
        """When to fire the catch-up run, or None if no catch-up is due."""
        if delay_minutes <= 0 or not self.catchup_needed(last_run, now):
            return None
        return now + timedelta(minutes=delay_minutes)


def build_scheduler(job, schedule: WeeklySchedule, *, last_run: datetime | None,
                    startup_delay_minutes: int = 0, now: datetime | None = None):
    """Wire the weekly job (plus any catch-up) into an APScheduler BlockingScheduler.

    startup_delay_minutes = 0 means always-on mode: cron only, with a one-hour misfire grace
    for reboots. > 0 means laptop mode: add the catch-up job when a slot was missed.
    """
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.date import DateTrigger

    now = now or datetime.now(ZoneInfo(schedule.tz))
    sched = BlockingScheduler(timezone=schedule.tz)
    fire_at = schedule.catchup_time(last_run, now, startup_delay_minutes)
    if fire_at:
        sched.add_job(job, DateTrigger(run_date=fire_at), id="catchup", name="catch-up run")
    day_names = ",".join(k for k, v in DAYS.items() if v in schedule.days)
    sched.add_job(
        job, CronTrigger(day_of_week=day_names, hour=schedule.hour, minute=schedule.minute),
        id="weekly", name="weekly run",
        misfire_grace_time=3600,  # APScheduler's default is 1 s: useless after a reboot
        coalesce=True,            # several missed windows collapse into one run
    )
    return sched
