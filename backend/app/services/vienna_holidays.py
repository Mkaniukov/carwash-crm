from __future__ import annotations

"""Statutory non-working days in Vienna.

Vienna follows the 13 federal holidays in § 7 Abs. 2 Arbeitsruhegesetz.
The Leopolditag is a school day for the provincial patron, not a public holiday.
Karfreitag is not a general day off.
"""

from datetime import date, timedelta


def easter_sunday(year: int) -> date:
    """Gregorian Easter Sunday (Anonymous algorithm)."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def vienna_public_holidays(year: int) -> list[tuple[date, str]]:
    """Official names as published by the City of Vienna."""
    easter = easter_sunday(year)
    return [
        (date(year, 1, 1), "Neujahr"),
        (date(year, 1, 6), "Heilige Drei Könige"),
        (easter + timedelta(days=1), "Ostermontag"),
        (date(year, 5, 1), "Staatsfeiertag"),
        (easter + timedelta(days=39), "Christi Himmelfahrt"),
        (easter + timedelta(days=50), "Pfingstmontag"),
        (easter + timedelta(days=60), "Fronleichnam"),
        (date(year, 8, 15), "Mariä Himmelfahrt"),
        (date(year, 10, 26), "Nationalfeiertag"),
        (date(year, 11, 1), "Allerheiligen"),
        (date(year, 12, 8), "Mariä Empfängnis"),
        (date(year, 12, 25), "Christtag"),
        (date(year, 12, 26), "Stefanitag"),
    ]


def vienna_holiday_name(day: date) -> str | None:
    for holiday, name in vienna_public_holidays(day.year):
        if holiday == day:
            return name
    return None
