from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query, Body
from sqlalchemy.orm import Session, joinedload
from datetime import datetime, timedelta
from pydantic import BaseModel, Field
from typing import Optional

from app.db.session import get_db
from app.core.security import require_role
from app.models.user import User
from app.models.booking import Booking, BookingSource
from app.models.service import Service
from app.models.settings import BusinessSettings
from app.models.work_time import WorkTime
from app.services.booking_service import create_booking_logic, raise_if_day_blocked
from app.services.email_service import send_cancellation_email, send_booking_notifications_to_owner_list
from app.models.blocked_date import BlockedDate
from app.services.holiday_blocks import list_blocked_dates, vienna_now, vienna_today
from app.core.schedule import get_work_hours_for_weekday


router = APIRouter(prefix="/worker", tags=["worker"])


class CreateBookingBody(BaseModel):
    client_name: str
    phone: str
    service_id: int
    start_time: str  # ISO format from frontend


# =====================================================
# CREATE BOOKING
# =====================================================
@router.post("/bookings")
def create_booking(
    body: CreateBookingBody,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    start_time = datetime.fromisoformat(body.start_time.replace("Z", "+00:00"))
    if start_time.tzinfo:
        start_time = start_time.replace(tzinfo=None)
    booking = create_booking_logic(
        db=db,
        client_name=body.client_name,
        phone=body.phone,
        email=None,
        service_id=body.service_id,
        start_time=start_time,
        source="worker",
        created_by=current_user.id,
    )
    background_tasks.add_task(send_booking_notifications_to_owner_list, booking.id)
    return {
        "id": booking.id,
        "client_name": booking.client_name,
        "phone": booking.phone,
        "service_id": booking.service_id,
        "start_time": booking.start_time,
        "end_time": booking.end_time,
        "status": booking.status,
        "source": booking.source,
    }


# =====================================================
# LIST BOOKINGS (all bookings, shared calendar with owner)
# =====================================================
@router.get("/bookings")
def list_bookings(
    from_date: Optional[str] = Query(None, alias="from"),
    to: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    q = db.query(Booking)
    if from_date:
        try:
            start = datetime.strptime(from_date, "%Y-%m-%d")
            q = q.filter(Booking.start_time >= start)
        except ValueError:
            pass
    if to:
        try:
            end = datetime.strptime(to, "%Y-%m-%d") + timedelta(days=1)
            q = q.filter(Booking.start_time < end)
        except ValueError:
            pass
    bookings = q.options(joinedload(Booking.service)).order_by(Booking.start_time).all()
    return [
        {
            "id": b.id,
            "client_name": b.client_name,
            "phone": b.phone,
            "email": b.email,
            "service_id": b.service_id,
            "service_price": b.service_price,
            "service_name": b.service.name if b.service else None,
            "start_time": b.start_time,
            "end_time": b.end_time,
            "status": b.status,
            "source": b.source,
            "created_by": b.created_by,
        }
        for b in bookings
    ]


# =====================================================
# CANCEL BOOKING (worker can cancel any; email sent only if booking not from worker)
# =====================================================
def _do_cancel_booking(booking_id: int, db: Session, background_tasks: BackgroundTasks):
    booking = db.query(Booking).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if str(booking.status) == "cancelled":
        raise HTTPException(status_code=400, detail="Already canceled")
    booking.status = "cancelled"
    db.commit()
    if booking.email and booking.source != BookingSource.worker:
        background_tasks.add_task(send_cancellation_email, booking.id)
    return {"message": "Booking canceled"}


@router.patch("/bookings/{booking_id}/cancel")
def cancel_booking_patch(
    booking_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    return _do_cancel_booking(booking_id, db, background_tasks)


@router.post("/bookings/{booking_id}/cancel")
def cancel_booking_post(
    booking_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    return _do_cancel_booking(booking_id, db, background_tasks)


# =====================================================
# GET ONE BOOKING
# =====================================================
@router.get("/bookings/{booking_id}")
def get_booking(
    booking_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    booking = (
        db.query(Booking)
        .options(joinedload(Booking.service))
        .filter(Booking.id == booking_id)
        .first()
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if str(booking.status) == "cancelled":
        raise HTTPException(status_code=400, detail="Booking is canceled")
    return {
        "id": booking.id,
        "client_name": booking.client_name,
        "phone": booking.phone,
        "email": booking.email,
        "service_id": booking.service_id,
        "service_price": booking.service_price,
        "service_name": booking.service.name if booking.service else None,
        "service_duration": booking.service.duration if booking.service else None,
        "start_time": booking.start_time,
        "end_time": booking.end_time,
        "status": booking.status,
    }


# =====================================================
# MARK COMPLETED (Erledigt — set status to completed only)
# =====================================================
@router.post("/bookings/{booking_id}/complete")
def mark_booking_completed(
    booking_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    """Кнопка «Erledigt»: установить status=completed без форм и оплаты."""
    booking = db.query(Booking).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if str(booking.status) == "cancelled":
        raise HTTPException(status_code=400, detail="Cannot complete canceled booking")
    if str(booking.status) == "completed":
        raise HTTPException(status_code=400, detail="Booking already completed")
    booking.status = "completed"
    db.commit()
    return {"message": "Erledigt", "status": "completed"}


# =====================================================
# UPDATE STATUS (booked | completed | cancelled)
# =====================================================
@router.patch("/bookings/{booking_id}/status")
def update_status(
    booking_id: int,
    new_status: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    if new_status not in ("booked", "completed", "cancelled"):
        raise HTTPException(status_code=400, detail="Invalid status")
    booking = db.query(Booking).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if str(booking.status) == "cancelled":
        raise HTTPException(status_code=400, detail="Cannot modify canceled booking")
    booking.status = new_status
    db.commit()
    return {"message": "Status updated"}


# =====================================================
# RESCHEDULE BOOKING (worker can reschedule any booking)
# =====================================================
@router.patch("/bookings/{booking_id}/reschedule")
def reschedule_booking(
    booking_id: int,
    new_start_time: datetime,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    booking = db.query(Booking).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")

    if str(booking.status) == "cancelled":
        raise HTTPException(status_code=400, detail="Cannot modify canceled booking")

    if new_start_time.tzinfo:
        new_start_time = new_start_time.replace(tzinfo=None)
    raise_if_day_blocked(db, new_start_time)

    service = db.query(Service).filter(Service.id == booking.service_id).first()
    settings = db.query(BusinessSettings).first()
    if not service or not settings:
        raise HTTPException(status_code=400, detail="Service or settings missing")

    new_end_time = new_start_time + timedelta(minutes=service.duration)

    weekday = new_start_time.weekday()
    day_hours = get_work_hours_for_weekday(settings, weekday)
    if not day_hours:
        raise HTTPException(status_code=400, detail="Closed on this day")
    work_start, work_end = day_hours
    if new_start_time.time() < work_start or new_end_time.time() > work_end:
        raise HTTPException(status_code=400, detail="Outside working hours")

    # Check overlap
    active_statuses = ("booked",)
    overlap = db.query(Booking).filter(
        Booking.id != booking_id,
        Booking.status.in_(active_statuses),
        Booking.start_time < new_end_time,
        Booking.end_time > new_start_time
    ).first()

    if overlap:
        raise HTTPException(status_code=400, detail="Time slot already booked")

    booking.start_time = new_start_time
    booking.end_time = new_end_time
    db.commit()

    return {"message": "Booking rescheduled"}


# =====================================================
# FILTER BOOKINGS BY DATE
# =====================================================
@router.get("/bookings/by-date")
def bookings_by_date(
    date: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker"))
):
    from datetime import datetime, timedelta

    selected_date = datetime.strptime(date, "%Y-%m-%d")

    start_of_day = datetime(selected_date.year, selected_date.month, selected_date.day)
    end_of_day = start_of_day + timedelta(days=1)

    bookings = db.query(Booking).filter(
        Booking.created_by == current_user.id,
        Booking.start_time >= start_of_day,
        Booking.start_time < end_of_day
    ).order_by(Booking.start_time).all()

    return [
        {
            "start_time": b.start_time.strftime("%Y-%m-%dT%H:%M:%S"),
            "end_time": b.end_time.strftime("%Y-%m-%dT%H:%M:%S")
        }
        for b in bookings
    ]


# =====================================================
# WORK TIME (Arbeitsbeginn / Arbeitsende)
# =====================================================
@router.post("/time/start")
def work_time_start(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    today = vienna_today()
    existing = (
        db.query(WorkTime)
        .filter(WorkTime.worker_id == current_user.id, WorkTime.date == today, WorkTime.end_time.is_(None))
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Shift already started today")
    wt = WorkTime(worker_id=current_user.id, start_time=vienna_now(), date=today)
    db.add(wt)
    db.commit()
    db.refresh(wt)
    return {"message": "Arbeitsbeginn", "id": wt.id, "start_time": wt.start_time}


@router.post("/time/end")
def work_time_end(
    pause_minutes: Optional[int] = Query(0, ge=0, le=480),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    today = vienna_today()
    wt = (
        db.query(WorkTime)
        .filter(WorkTime.worker_id == current_user.id, WorkTime.date == today, WorkTime.end_time.is_(None))
        .first()
    )
    if not wt:
        raise HTTPException(status_code=400, detail="No active shift found for today")
    end = vienna_now()
    wt.end_time = end
    wt.pause_minutes = pause_minutes or 0
    delta = (end - wt.start_time).total_seconds() / 3600 - (wt.pause_minutes / 60)
    wt.total_hours = round(max(0, delta), 2)
    db.commit()
    return {"message": "Arbeitsende", "total_hours": float(wt.total_hours)}


class WorkTimeUpdateBody(BaseModel):
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    pause_minutes: Optional[int] = Field(None, ge=0, le=480)


def _parse_dt(s: str | None):
    if not s:
        return None
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt.replace(tzinfo=None) if dt.tzinfo else dt


def _recalc_total_hours(start: datetime, end: datetime | None, pause_minutes: int):
    if end is None:
        return None
    if end < start:
        raise HTTPException(status_code=400, detail="end_time must be >= start_time")
    delta = (end - start).total_seconds() / 3600 - (pause_minutes / 60)
    return round(max(0, delta), 2)


@router.put("/time/{time_id}")
def work_time_update(
    time_id: int,
    body: WorkTimeUpdateBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    """Worker can edit only their own work time records. total_hours recalculated on backend."""
    wt = db.query(WorkTime).filter(WorkTime.id == time_id).first()
    if not wt:
        raise HTTPException(status_code=404, detail="Work time record not found")
    if wt.worker_id != current_user.id:
        raise HTTPException(status_code=403, detail="Can only edit own work time")
    start = _parse_dt(body.start_time) if body.start_time else wt.start_time
    end = wt.end_time
    if body.end_time is not None:
        if isinstance(body.end_time, str) and body.end_time.strip() == "":
            end = None
        else:
            end = _parse_dt(body.end_time) if body.end_time else end
    pause = body.pause_minutes if body.pause_minutes is not None else wt.pause_minutes
    wt.start_time = start
    wt.end_time = end
    wt.pause_minutes = pause
    wt.total_hours = _recalc_total_hours(start, end, pause)
    db.commit()
    db.refresh(wt)
    return {
        "id": wt.id,
        "date": wt.date.isoformat(),
        "start_time": wt.start_time.isoformat(),
        "end_time": wt.end_time.isoformat() if wt.end_time else None,
        "pause_minutes": wt.pause_minutes,
        "total_hours": float(wt.total_hours) if wt.total_hours is not None else None,
    }


@router.get("/time")
def work_time_list(
    year: Optional[int] = Query(None),
    month: Optional[int] = Query(None, ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    q = db.query(WorkTime).filter(WorkTime.worker_id == current_user.id)
    if year is not None:
        from sqlalchemy import extract
        q = q.filter(extract("year", WorkTime.date) == year)
    if month is not None:
        from sqlalchemy import extract
        q = q.filter(extract("month", WorkTime.date) == month)
    rows = q.order_by(WorkTime.date.desc(), WorkTime.start_time.desc()).all()
    return [
        {
            "id": r.id,
            "date": r.date.isoformat(),
            "start_time": r.start_time.isoformat() if r.start_time else None,
            "end_time": r.end_time.isoformat() if r.end_time else None,
            "pause_minutes": r.pause_minutes,
            "total_hours": float(r.total_hours) if r.total_hours is not None else None,
        }
        for r in rows
    ]


def _worker_blocked_row_dict(row: BlockedDate, db: Session) -> dict:
    creator_name = None
    if row.created_by:
        u = db.query(User).filter(User.id == row.created_by).first()
        creator_name = u.username if u else None
    return {
        "id": row.id,
        "block_date": row.block_date.isoformat(),
        "note": row.note or "",
        "kind": row.kind,
        "creator_username": creator_name,
    }


class WorkerBlockedDateBody(BaseModel):
    date: str
    note: Optional[str] = None


@router.get("/blocked-dates")
def worker_list_blocked_dates(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    return list_blocked_dates(db)


@router.post("/blocked-dates")
def worker_add_blocked_date(
    body: WorkerBlockedDateBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    try:
        d = datetime.strptime(body.date.strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format")
    if db.query(BlockedDate).filter(BlockedDate.block_date == d).first():
        raise HTTPException(status_code=400, detail="This date is already blocked")
    row = BlockedDate(
        block_date=d,
        note=(body.note or "").strip() or None,
        kind="worker_block",
        created_by=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _worker_blocked_row_dict(row, db)


@router.delete("/blocked-dates/{row_id}")
def worker_delete_blocked_date(
    row_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("worker")),
):
    row = db.query(BlockedDate).filter(BlockedDate.id == row_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")
    if row.kind != "worker_block" or row.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Can only remove your own day blocks")
    db.delete(row)
    db.commit()
    return {"message": "Deleted"}