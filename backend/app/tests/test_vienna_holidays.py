from datetime import date

from app.services.vienna_holidays import vienna_holiday_name, vienna_public_holidays

# Dates published by the City of Vienna: https://www.wien.gv.at/inhalt/feiertage
WIEN_2026 = {
    date(2026, 1, 1): "Neujahr",
    date(2026, 1, 6): "Heilige Drei Könige",
    date(2026, 4, 6): "Ostermontag",
    date(2026, 5, 1): "Staatsfeiertag",
    date(2026, 5, 14): "Christi Himmelfahrt",
    date(2026, 5, 25): "Pfingstmontag",
    date(2026, 6, 4): "Fronleichnam",
    date(2026, 8, 15): "Mariä Himmelfahrt",
    date(2026, 10, 26): "Nationalfeiertag",
    date(2026, 11, 1): "Allerheiligen",
    date(2026, 12, 8): "Mariä Empfängnis",
    date(2026, 12, 25): "Christtag",
    date(2026, 12, 26): "Stefanitag",
}

WIEN_2027 = {
    date(2027, 1, 1): "Neujahr",
    date(2027, 1, 6): "Heilige Drei Könige",
    date(2027, 3, 29): "Ostermontag",
    date(2027, 5, 1): "Staatsfeiertag",
    date(2027, 5, 6): "Christi Himmelfahrt",
    date(2027, 5, 17): "Pfingstmontag",
    date(2027, 5, 27): "Fronleichnam",
    date(2027, 8, 15): "Mariä Himmelfahrt",
    date(2027, 10, 26): "Nationalfeiertag",
    date(2027, 11, 1): "Allerheiligen",
    date(2027, 12, 8): "Mariä Empfängnis",
    date(2027, 12, 25): "Christtag",
    date(2027, 12, 26): "Stefanitag",
}


def test_vienna_2026_matches_city_list():
    assert dict(vienna_public_holidays(2026)) == WIEN_2026


def test_vienna_2027_matches_city_list():
    assert dict(vienna_public_holidays(2027)) == WIEN_2027


def test_lookup_and_non_holiday():
    assert vienna_holiday_name(date(2026, 5, 14)) == "Christi Himmelfahrt"
    assert vienna_holiday_name(date(2026, 4, 5)) is None  # Easter Sunday
    assert vienna_holiday_name(date(2026, 11, 15)) is None  # Leopolditag
