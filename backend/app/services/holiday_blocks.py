from __future__ import annotations

"""Keep statutory Vienna holidays in the closed-day list, separate from worker locks."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.blocked_date import BlockedDate
from app.models.official_holiday_dismissal import OfficialHolidayDismissal
from app.models.user import User
from app.services.vienna_holidays import vienna_holiday_name, vienna_public_holidays

VIENNA = ZoneInfo("Europe/Vienna")
# Public calendar can be paged several years ahead; bookings beyond this still
# go through is_day_closed(), which calculates the holiday from the date.
CALENDAR_YEARS_AHEAD = 5


def _note_should_use_official_name(note: str | None, official: str) -> bool:
    cleaned = (note or "").strip()
    if not cleaned:
        return True
    folded = cleaned.casefold()
    if folded == official.casefold():
        return cleaned != official
    return official == "Pfingstmontag" and folded == "pfingstenmontag"


def vienna_today() -> date:
    return datetime.now(VIENNA).date()


def vienna_now() -> datetime:
    """Naive local time in Vienna, same convention as booking timestamps."""
    return datetime.now(VIENNA).replace(tzinfo=None)


def _dismissed_dates(db: Session) -> set[date]:
    return {row[0] for row in db.query(OfficialHolidayDismissal.block_date).all()}


def dismiss_official_holiday(db: Session, day: date) -> None:
    if vienna_holiday_name(day) is None:
        return
    if db.query(OfficialHolidayDismissal).filter(OfficialHolidayDismissal.block_date == day).first():
        return
    db.add(OfficialHolidayDismissal(block_date=day))


def clear_official_dismissal(db: Session, day: date) -> None:
    row = db.query(OfficialHolidayDismissal).filter(OfficialHolidayDismissal.block_date == day).first()
    if row:
        db.delete(row)


def virtual_holiday_id(day: date) -> int:
    return -int(day.strftime("%Y%m%d"))


def date_from_virtual_holiday_id(row_id: int) -> date | None:
    if row_id >= 0:
        return None
    raw = f"{-row_id:08d}"
    try:
        day = date(int(raw[:4]), int(raw[4:6]), int(raw[6:8]))
    except ValueError:
        return None
    if vienna_holiday_name(day) is None:
        return None
    return day


def ensure_official_holidays(db: Session, today: date | None = None) -> None:
    """Insert this year's and next year's statutory holidays when the day is free.

    A worker lock already stored on that date is left untouched. Removed
    holidays stay removed via official_holiday_dismissals.
    """
    today = today or vienna_today()
    dismissed = _dismissed_dates(db)
    changed = False
    for year in (today.year, today.year + 1):
        for day, name in vienna_public_holidays(year):
            if day in dismissed:
                continue
            existing = db.query(BlockedDate).filter(BlockedDate.block_date == day).first()
            if existing is None:
                try:
                    with db.begin_nested():
                        db.add(BlockedDate(block_date=day, note=name, kind="holiday", created_by=None))
                    changed = True
                except IntegrityError:
                    continue
            elif existing.kind == "holiday" and _note_should_use_official_name(existing.note, name):
                existing.note = name
                changed = True
    if changed:
        db.commit()


def is_day_closed(db: Session, day: date) -> bool:
    if db.query(BlockedDate).filter(BlockedDate.block_date == day).first():
        return True
    if vienna_holiday_name(day) is None:
        return False
    dismissed = db.query(OfficialHolidayDismissal).filter(OfficialHolidayDismissal.block_date == day).first()
    return dismissed is None


def calendar_blocked_dates(db: Session, today: date | None = None) -> tuple[list[str], list[str]]:
    """ISO dates closed on the public calendar, and dismissed statutory dates."""
    today = today or vienna_today()
    closed = {row[0] for row in db.query(BlockedDate.block_date).all()}
    dismissed = _dismissed_dates(db)
    for year in range(today.year, today.year + CALENDAR_YEARS_AHEAD + 1):
        for day, _name in vienna_public_holidays(year):
            if day not in dismissed:
                closed.add(day)
    return (
        sorted(day.isoformat() for day in closed),
        sorted(day.isoformat() for day in dismissed),
    )


def _row_dict(row: BlockedDate, usernames: dict[int, str]) -> dict:
    return {
        "id": row.id,
        "block_date": row.block_date.isoformat(),
        "note": row.note or "",
        "kind": row.kind,
        "creator_username": usernames.get(row.created_by) if row.created_by else None,
        "official": vienna_holiday_name(row.block_date) is not None and row.kind == "holiday",
    }


def list_blocked_dates(db: Session, today: date | None = None, *, sync: bool = False) -> list[dict]:
    """Stored blocks plus statutory holidays hidden behind a worker lock.

    sync=True writes this year and next year into the table. The worker
    calendar only reads; the owner list and process startup do the write.
    """
    today = today or vienna_today()
    if sync:
        ensure_official_holidays(db, today)
    rows = db.query(BlockedDate).order_by(BlockedDate.block_date).all()
    user_ids = {row.created_by for row in rows if row.created_by}
    usernames = {}
    if user_ids:
        usernames = {
            user.id: user.username
            for user in db.query(User).filter(User.id.in_(user_ids)).all()
        }
    payload = [_row_dict(row, usernames) for row in rows]
    holiday_dates = {row.block_date for row in rows if row.kind == "holiday"}
    dismissed = _dismissed_dates(db)
    for year in (today.year, today.year + 1):
        for day, name in vienna_public_holidays(year):
            if day in dismissed or day in holiday_dates:
                continue
            payload.append({
                "id": virtual_holiday_id(day),
                "block_date": day.isoformat(),
                "note": name,
                "kind": "holiday",
                "creator_username": None,
                "official": True,
            })
    payload.sort(key=lambda item: item["block_date"])
    return payload
