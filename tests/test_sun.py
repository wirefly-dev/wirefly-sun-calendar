"""The sun's events and position, against astral (another implementation) and known cases."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from astral import Observer
from astral.sun import azimuth, dawn, dusk, elevation, noon, sunrise, sunset
from hypothesis import given, settings
from hypothesis import strategies as st

from wirefly_sun_calendar.sun import DEPTH, EVENTS, events_on, place, position, refraction

PARIS = (48.8566, 2.3522)
TZ = ZoneInfo("Europe/Paris")
ASTRAL = {"dawn": dawn, "sunrise": sunrise, "noon": noon, "sunset": sunset, "dusk": dusk}
CLOSE = timedelta(seconds=75)


def theirs(lat, lon, event, day, tz):
    try:
        return ASTRAL[event](Observer(lat, lon), date=day, tzinfo=tz)
    except ValueError:  # astral: the sun never reaches that depth that day
        return None


@pytest.mark.parametrize(
    ("lat", "lon", "day", "tz"),
    [
        (*PARIS, date(2026, 6, 21), "Europe/Paris"),
        (*PARIS, date(2026, 12, 15), "Europe/Paris"),
        (*PARIS, date(2026, 3, 29), "Europe/Paris"),  # the clocks go forward that night
        (*PARIS, date(2026, 10, 25), "Europe/Paris"),  # and back
        (-33.87, 151.21, date(2026, 3, 1), "Australia/Sydney"),
        (40.71, -74.0, date(2026, 11, 1), "America/New_York"),
        (0.0, 0.0, date(2026, 9, 22), "UTC"),
        (35.68, 139.69, date(2026, 7, 7), "Asia/Tokyo"),
        (-54.8, -68.3, date(2026, 1, 10), "America/Argentina/Ushuaia"),
        (19.43, -99.13, date(2025, 2, 2), "America/Mexico_City"),
    ],
)
def test_events_agree_with_astral(lat, lon, day, tz) -> None:
    z = ZoneInfo(tz)
    mine = events_on(lat, lon, day, z)
    for event in EVENTS:
        other = theirs(lat, lon, event, day, z)
        if other is None or other.date() != day:
            continue
        assert mine[event] is not None, event
        assert abs(mine[event] - other) < CLOSE, (event, mine[event], other)
        assert mine[event].tzinfo is z and mine[event].date() == day


def test_the_order_of_a_day() -> None:
    e = events_on(*PARIS, date(2026, 12, 15), TZ)
    assert e["dawn"] < e["sunrise"] < e["noon"] < e["sunset"] < e["dusk"]
    assert e["sunrise"].strftime("%H:%M") in ("08:37", "08:38") and e["sunset"].strftime("%H:%M") in ("16:53", "16:54")


def test_polar_night_and_day() -> None:
    tromso = (69.65, 18.96)
    winter = events_on(*tromso, date(2026, 12, 21), ZoneInfo("Europe/Oslo"))
    assert winter["sunrise"] is None and winter["sunset"] is None and winter["noon"] is not None
    assert winter["dawn"] is not None  # twilight at noon
    summer = events_on(*tromso, date(2026, 6, 21), ZoneInfo("Europe/Oslo"))
    assert summer["sunrise"] is None and summer["sunset"] is None and summer["dusk"] is None
    assert position(*tromso, summer["noon"])["elevation"] > 40
    pole = events_on(90, 0, date(2026, 12, 21), UTC)
    assert pole["sunrise"] is None and pole["dawn"] is None


def test_no_dusk_in_june_up_north() -> None:
    e = events_on(59.33, 18.07, date(2026, 6, 21), ZoneInfo("Europe/Stockholm"))  # Stockholm
    assert e["sunrise"] is not None and e["sunset"] is not None
    assert e["dusk"] is None or e["dusk"].hour < 2 or e["dusk"].hour == 23


def test_the_system_time_zone_by_default() -> None:
    e = events_on(*PARIS, date(2026, 6, 21))
    assert e["noon"].tzinfo is not None
    assert e["noon"].utcoffset() == datetime(2026, 6, 21, 12).astimezone().utcoffset()


@pytest.mark.parametrize(
    "at",
    [
        datetime(2026, 6, 21, 14, 0, tzinfo=TZ),
        datetime(2026, 12, 15, 9, 0, tzinfo=TZ),
        datetime(2026, 12, 15, 23, 0, tzinfo=TZ),
        datetime(2026, 3, 20, 7, 0, tzinfo=TZ),
    ],
)
def test_position_agrees_with_astral(at) -> None:
    p = position(*PARIS, at)
    assert abs(p["elevation"] - elevation(Observer(*PARIS), at)) < 0.1
    assert abs(p["azimuth"] - azimuth(Observer(*PARIS), at)) < 0.2
    assert 0 <= p["azimuth"] < 360


def test_position_at_noon_is_south_in_the_north() -> None:
    e = events_on(*PARIS, date(2026, 6, 21), TZ)
    p = position(*PARIS, e["noon"])
    assert abs(p["azimuth"] - 180) < 1 and abs(p["true_elevation"] - (90 - 48.8566 + 23.44)) < 0.3
    south = events_on(-33.87, 151.21, date(2026, 6, 21), ZoneInfo("Australia/Sydney"))
    assert (
        abs(position(-33.87, 151.21, south["noon"])["azimuth"] % 360) < 1
        or abs(position(-33.87, 151.21, south["noon"])["azimuth"] - 360) < 1
    )


def test_at_sunrise_the_sun_is_on_the_horizon() -> None:
    e = events_on(*PARIS, date(2026, 6, 21), TZ)
    assert abs(position(*PARIS, e["sunrise"])["true_elevation"] + 0.833) < 0.05
    assert abs(position(*PARIS, e["dusk"])["true_elevation"] + 6) < 0.05


def test_refraction() -> None:
    assert refraction(90) == 0
    assert 0.45 < refraction(0) < 0.6  # about half a degree at the horizon
    assert refraction(45) < refraction(10) < refraction(1)
    assert refraction(-10) < 0.05


@pytest.mark.parametrize(
    ("lat", "lon", "want"),
    [("48.8566", "2.3522", (48.8566, 2.3522)), (" -33,87 ", "151.21", (-33.87, 151.21)), (0, -180, (0.0, -180.0))],
)
def test_place(lat, lon, want) -> None:
    assert place(lat, lon) == want


@pytest.mark.parametrize(
    ("lat", "lon", "text"),
    [
        ("", "2", "give the latitude"),
        ("48", " ", "give the longitude"),
        ("north", "2", "is not a number"),
        ("91", "2", "between -90 and 90"),
        ("48", "-181", "between -180 and 180"),
        ("nan", "2", "between"),
        ("inf", "2", "between"),
        ("${LATITUDE}", "2", "is not a number"),
    ],
)
def test_a_wrong_place(lat, lon, text) -> None:
    with pytest.raises(ValueError, match=text):
        place(lat, lon)


ZONES = ["UTC", "Europe/Paris", "America/Los_Angeles", "Asia/Kolkata", "Pacific/Auckland", "Pacific/Kiritimati"]


@settings(max_examples=300, deadline=None)
@given(
    st.floats(-89, 89),
    st.floats(-180, 180),
    st.dates(date(1990, 1, 1), date(2060, 12, 31)),
    st.sampled_from(ZONES),
)
def test_fuzz_the_sun_is_where_each_event_says(lat, lon, day, tz) -> None:
    """At each event found, the sun is at that event's depth: checked with the position, anywhere on Earth."""
    mine = events_on(lat, lon, day, ZoneInfo(tz))
    json.dumps({k: v.isoformat() if v else None for k, v in mine.items()})
    for event, at in mine.items():
        if at is None:
            continue
        assert at.date() == day
        if event != "noon":
            # a second of rounding at the shallowest angles is worth a few hundredths of a degree
            assert abs(position(lat, lon, at)["true_elevation"] + DEPTH[event]) < 0.05, (event, at)


@settings(max_examples=300, deadline=None)
@given(
    st.floats(-55, 55),
    st.floats(-180, 180),
    st.dates(date(1990, 1, 1), date(2060, 12, 31)),
    st.sampled_from(ZONES),
)
def test_fuzz_against_astral(lat, lon, day, tz) -> None:
    """Astral's own solver drifts near the polar circles (its sunrise there is not at -0.833°): mid-latitudes."""
    z = ZoneInfo(tz)
    mine = events_on(lat, lon, day, z)
    for event in EVENTS:
        other = theirs(lat, lon, event, day, z)
        near_midnight = (
            other is not None and min(other.hour * 60 + other.minute, 1440 - other.hour * 60 - other.minute) < 5
        )
        if other is not None and other.date() == day and mine[event] is not None and not near_midnight:
            assert abs(mine[event] - other) < CLOSE, (event, mine[event], other)


@settings(max_examples=300, deadline=None)
@given(st.floats(-90, 90), st.floats(-180, 180), st.datetimes(datetime(1950, 1, 1), datetime(2100, 1, 1)))
def test_fuzz_position_is_always_a_place_in_the_sky(lat, lon, at) -> None:
    p = position(lat, lon, at.replace(tzinfo=UTC))
    assert -91 <= p["true_elevation"] <= 90 and 0 <= p["azimuth"] < 360
    assert p["elevation"] >= p["true_elevation"]
