"""Расписание планировщика: cron в UTC, не зависит от перезапусков бэкенда.

Времена срабатываний считаются итеративно через
trigger.get_next_fire_time(previous, now). Проверяется реальное поведение:
фактические срабатывания зарегистрированных джоб совпадают с константой
SCHEDULE_UTC при любом моменте старта, а при перезапусках бэкенда каждый час,
каждые 3 и каждые 5 часов каждая джоба все равно срабатывает не реже своего
периода. Отдельные тесты показывают, что сама проверка ловит плохие
расписания (старый interval со сдвигом, чужая минута, нет UTC, сутки вместо
шести часов). Эти тесты зеленые: они доказывают чувствительность проверки.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.main import SCHEDULE_UTC, setup_scheduler_jobs

JOB_IDS = [
    "prediction_reminders",
    "fork_update_emails",
    "contradiction_recheck",
    "attachment_gc",
    "attachment_version_gc",
    "checkpoint_blob_gc",
    "checkpoint_anchor",
    "checkpoint_anchor_upgrade",
]

WINDOW = timedelta(days=7)
DAY = timedelta(days=1)
SIX_HOURS = timedelta(hours=6)
# Старты на седьмой минуте: ни один старт не совпадает с моментом срабатывания.
START_BASE = datetime(2026, 12, 11, 0, 7, 0, tzinfo=timezone.utc)
START_STEP = timedelta(hours=3)
RESTART_PERIODS = [timedelta(hours=1), timedelta(hours=3), timedelta(hours=5)]


def _load_jobs():
    scheduler = AsyncIOScheduler()
    setup_scheduler_jobs(scheduler)
    return {job.id: job for job in scheduler.get_jobs()}


def _hours(spec):
    return [int(part) for part in str(spec["hour"]).split(",")]


def _period(job_id):
    return SIX_HOURS if job_id == "checkpoint_anchor_upgrade" else DAY


def _expected_times(start, end, spec):
    """Срабатывания в окне [start, end), вычисленные прямо из константы."""
    times = []
    day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    while day < end:
        for hour in _hours(spec):
            t = day.replace(hour=hour, minute=spec["minute"])
            if start <= t < end:
                times.append(t)
        day += DAY
    return sorted(times)


def _fire_times(trigger, start, end):
    """Фактические срабатывания триггера в окне, итеративно."""
    times = []
    previous = None
    now = start
    while True:
        nxt = trigger.get_next_fire_time(previous, now)
        if nxt is None or nxt >= end:
            break
        times.append(nxt)
        previous = nxt
        now = nxt + timedelta(minutes=1)
    return times


def _schedule_problems(job_id, trigger, start):
    """Нарушения утвержденного расписания. Пустой список означает все верно."""
    if not isinstance(trigger, CronTrigger):
        return [f"{job_id}: триггер {type(trigger).__name__}, нужен cron"]
    problems = []
    if trigger.timezone != timezone.utc:
        problems.append(f"{job_id}: часовой пояс {trigger.timezone}, нужен UTC")
    end = start + WINDOW
    got = _fire_times(trigger, start, end)
    want = _expected_times(start, end, SCHEDULE_UTC[job_id])
    if not want:
        problems.append(f"{job_id}: пустое ожидаемое расписание")
    if got != want:
        problems.append(f"{job_id}: срабатывания {got[:4]} не совпадают с {want[:4]} (старт {start})")
    return problems


def _simulate_restarts(make_trigger, restart_every, start0):
    """Бэкенд перезапускается каждые restart_every. Каждый экземпляр
    планировщика строит расписание заново от своего старта и живет до
    следующего перезапуска: учитываются только срабатывания внутри его жизни."""
    end = start0 + WINDOW
    fired = []
    start = start0
    while start < end:
        stop = min(start + restart_every, end)
        fired.extend(_fire_times(make_trigger(start), start, stop))
        start += restart_every
    return fired


def _gap_problems(fired, start0, period):
    """Джоба обязана срабатывать не реже period на всем окне."""
    if not fired:
        return ["ни одного срабатывания за неделю"]
    end = start0 + WINDOW
    problems = []
    if fired[0] - start0 > period:
        problems.append(f"первое срабатывание только через {fired[0] - start0}")
    if end - fired[-1] > period:
        problems.append(f"после последнего срабатывания прошло {end - fired[-1]}")
    for a, b in zip(fired, fired[1:]):
        if b - a > period:
            problems.append(f"разрыв {b - a} между {a} и {b}")
    return problems


def _old_interval_trigger(start, hours):
    """Прежняя схема: interval, первый запуск через hours после старта."""
    return IntervalTrigger(hours=hours, start_date=start + timedelta(hours=hours), timezone=timezone.utc)


def test_jobs_registered():
    assert set(_load_jobs()) == set(JOB_IDS)
    assert set(SCHEDULE_UTC) == set(JOB_IDS)


def test_job_settings():
    for job_id, job in _load_jobs().items():
        assert isinstance(job.trigger, CronTrigger), job_id
        assert job.misfire_grace_time == 600, job_id
        assert job.max_instances == 1, job_id
        assert job.coalesce is True, job_id


def test_schedule_matches_constants_for_any_start():
    jobs = _load_jobs()
    start = START_BASE
    while start < START_BASE + WINDOW:
        for job_id, job in jobs.items():
            assert _schedule_problems(job_id, job.trigger, start) == [], (job_id, start)
        start += START_STEP


def test_jobs_fire_despite_frequent_restarts():
    jobs = _load_jobs()
    for restart_every in RESTART_PERIODS:
        for job_id, job in jobs.items():
            fired = _simulate_restarts(lambda _start, t=job.trigger: t, restart_every, START_BASE)
            assert _gap_problems(fired, START_BASE, _period(job_id)) == [], (job_id, restart_every)


def test_check_catches_old_interval_schedule():
    """Старая схема при перезапусках чаще раза в сутки не срабатывает вообще."""
    fired = _simulate_restarts(lambda start: _old_interval_trigger(start, 24), START_STEP, START_BASE)
    assert fired == []
    assert _gap_problems(fired, START_BASE, DAY)
    assert _schedule_problems("prediction_reminders", _old_interval_trigger(START_BASE, 24), START_BASE)


def test_check_catches_wrong_minute():
    trigger = CronTrigger(hour=6, minute=1, second=0, timezone=timezone.utc)
    assert _schedule_problems("prediction_reminders", trigger, START_BASE)


def test_check_catches_missing_utc():
    trigger = CronTrigger(hour=3, minute=0, second=0)
    assert _schedule_problems("contradiction_recheck", trigger, START_BASE)


def test_check_catches_daily_instead_of_six_hourly():
    trigger = CronTrigger(hour=1, minute=15, second=0, timezone=timezone.utc)
    fired = _simulate_restarts(lambda _start: trigger, START_STEP, START_BASE)
    assert _schedule_problems("checkpoint_anchor_upgrade", trigger, START_BASE)
    assert _gap_problems(fired, START_BASE, SIX_HOURS)


def test_main_registers_jobs_in_one_place():
    """Страховка от второй, забытой регистрации: все джобы только через setup_scheduler_jobs."""
    source = Path(__file__).resolve().parent.parent.joinpath("app", "main.py").read_text(encoding="utf-8")
    assert source.count("scheduler.add_job(") == 1
    assert source.count("setup_scheduler_jobs(scheduler)") == 1
