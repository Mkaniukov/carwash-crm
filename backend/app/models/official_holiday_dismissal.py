from sqlalchemy import Column, Integer, Date

from app.db.session import Base


class OfficialHolidayDismissal(Base):
    """One statutory Vienna holiday the owner removed from the closed-day list."""

    __tablename__ = "official_holiday_dismissals"

    id = Column(Integer, primary_key=True, index=True)
    block_date = Column(Date, nullable=False, unique=True, index=True)
