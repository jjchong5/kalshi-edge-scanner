from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from kalshikit import WeeklySchedule

ET = ZoneInfo("America/New_York")


def et(*args):
    return datetime(*args, tzinfo=ET)


MON_7AM = WeeklySchedule.parse("mon", 7)


def test_most_recent_slot_same_week():
    # Wed 2026-10-14 -> previous Mon 2026-10-12 07:00 ET
    assert MON_7AM.most_recent_slot(et(2026, 10, 14, 12)) == et(2026, 10, 12, 7)


def test_slot_later_today_rolls_back_a_week():
    assert MON_7AM.most_recent_slot(et(2026, 10, 12, 6, 59)) == et(2026, 10, 5, 7)
    assert MON_7AM.most_recent_slot(et(2026, 10, 12, 7, 0)) == et(2026, 10, 12, 7)


def test_multiple_days_pick_latest():
    s = WeeklySchedule.parse("mon,thu", 7)
    assert s.most_recent_slot(et(2026, 10, 17, 9)) == et(2026, 10, 15, 7)  # Sat -> Thu


def test_slot_is_wall_clock_across_dst():
    # US DST ends Sun 2026-11-01. The Mon 11-02 slot is still 07:00 local (now UTC-5, not -4).
    slot = MON_7AM.most_recent_slot(datetime(2026, 11, 2, 15, tzinfo=timezone.utc))
    assert slot == et(2026, 11, 2, 7) and slot.utcoffset() == timedelta(hours=-5)


def test_now_in_utc_is_converted():
    # 2026-10-12 10:30 UTC is 06:30 ET Monday: this week's slot hasn't happened yet.
    assert MON_7AM.most_recent_slot(datetime(2026, 10, 12, 10, 30, tzinfo=timezone.utc)) == \
        et(2026, 10, 5, 7)


def test_catchup_needed():
    now = et(2026, 10, 13, 9)  # Tue
    assert MON_7AM.catchup_needed(et(2026, 10, 6, 7, 5), now)         # missed Mon 10-12
    assert not MON_7AM.catchup_needed(et(2026, 10, 12, 7, 5), now)    # ran after the slot
    assert not MON_7AM.catchup_needed(None, now)                      # fresh install
    naive_utc = datetime(2026, 10, 12, 11, 30)                        # = 07:30 ET
    assert not MON_7AM.catchup_needed(naive_utc, now)


def test_catchup_time_only_in_laptop_mode():
    now = et(2026, 10, 13, 9)
    stale = et(2026, 10, 1)
    assert MON_7AM.catchup_time(stale, now, 15) == now + timedelta(minutes=15)
    assert MON_7AM.catchup_time(stale, now, 0) is None


def test_parse_validation():
    with pytest.raises(ValueError):
        WeeklySchedule.parse("funday", 7)
    with pytest.raises(ValueError):
        WeeklySchedule.parse("mon", 24)


def test_build_scheduler_wires_jobs():
    pytest.importorskip("apscheduler")
    from kalshikit.schedule import build_scheduler

    now = et(2026, 10, 13, 9)
    s = build_scheduler(lambda: None, MON_7AM, last_run=et(2026, 10, 1),
                        startup_delay_minutes=15, now=now)
    ids = {j.id for j in s.get_jobs()}
    assert ids == {"catchup", "weekly"}
    s = build_scheduler(lambda: None, MON_7AM, last_run=et(2026, 10, 1), now=now)
    assert {j.id for j in s.get_jobs()} == {"weekly"}
