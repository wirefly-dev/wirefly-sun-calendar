"""The sun, computed here: its events of a day (dawn, sunrise, noon, sunset, dusk) and its position.

The NOAA solar calculator's formulas (NOAA Global Monitoring Laboratory, "General Solar Position
Calculations"): within about a minute of other calculators at mid-latitudes, a few minutes near the polar
circles (the sun crosses the horizon at a shallow angle there); the sun's apparent disc and the atmosphere's
refraction included. No network, no dependency.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta, tzinfo

# how far below the horizon the sun's centre is at each event, in degrees (sunrise and sunset: the top of the
# disc touches the horizon, refraction included; dawn and dusk: civil twilight)
DEPTH = {"dawn": 6.0, "sunrise": 0.833, "sunset": 0.833, "dusk": 6.0}
EVENTS = ("dawn", "sunrise", "noon", "sunset", "dusk")
RISING = ("dawn", "sunrise")


def julian_century(at: datetime) -> float:
    jd = at.timestamp() / 86400 + 2440587.5
    return (jd - 2451545.0) / 36525


def declination_and_eot(t: float) -> tuple[float, float]:
    """The sun's declination (degrees) and the equation of time (minutes) at Julian century `t`."""
    l0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    mr = math.radians(m)
    c = (
        math.sin(mr) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + math.sin(2 * mr) * (0.019993 - 0.000101 * t)
        + math.sin(3 * mr) * 0.000289
    )
    omega = math.radians(125.04 - 1934.136 * t)
    apparent = math.radians(l0 + c - 0.00569 - 0.00478 * math.sin(omega))
    eps0 = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60
    eps = math.radians(eps0 + 0.00256 * math.cos(omega))
    decl = math.degrees(math.asin(math.sin(eps) * math.sin(apparent)))
    y = math.tan(eps / 2) ** 2
    l0r = math.radians(l0)
    eot = 4 * math.degrees(
        y * math.sin(2 * l0r)
        - 2 * e * math.sin(mr)
        + 4 * e * y * math.sin(mr) * math.cos(2 * l0r)
        - 0.5 * y * y * math.sin(4 * l0r)
        - 1.25 * e * e * math.sin(2 * mr)
    )
    return decl, eot


def _minutes(event: str, lat: float, lon: float, day: date, guess: float) -> float | None:
    """Minutes after 00:00 UTC of `day` when `event` happens, from a first guess; None when it does not."""
    midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)
    minutes = guess
    for _ in range(3):  # the sun moves during the day: compute again at the time found
        decl, eot = declination_and_eot(julian_century(midnight + timedelta(minutes=minutes)))
        if event == "noon":
            minutes = 720 - 4 * lon - eot
            continue
        latr, declr = math.radians(lat), math.radians(decl)
        cos_h = math.cos(math.radians(90 + DEPTH[event])) / (math.cos(latr) * math.cos(declr)) - math.tan(
            latr
        ) * math.tan(declr)
        if not -1 <= cos_h <= 1:
            return None  # the sun stays above (or below) that depth all day
        h = math.degrees(math.acos(cos_h))
        minutes = 720 - 4 * (lon + (h if event in RISING else -h)) - eot
    return minutes


def events_on(lat: float, lon: float, day: date, tz: tzinfo | None = None) -> dict[str, datetime | None]:
    """The sun's events on the local day `day`, as aware datetimes in `tz` (None: the system's time zone).

    An event that does not happen that day (polar day or night, twilight all night in summer up north) is None.
    """
    out: dict[str, datetime | None] = {}
    for event in EVENTS:
        found = []
        for d in (day - timedelta(days=1), day, day + timedelta(days=1)):  # far from the time zone's meridian
            m = _minutes(event, lat, lon, d, 720 - 4 * lon)
            if m is None:
                continue
            at = datetime(d.year, d.month, d.day, tzinfo=UTC) + timedelta(minutes=m)
            local = at.astimezone(tz) if tz is not None else at.astimezone()
            if local.date() == day:
                found.append(local.replace(microsecond=0))
        out[event] = min(found) if found else None  # two in one day (just after and before midnight): the first
    return out


def refraction(elevation: float) -> float:
    """Degrees the atmosphere lifts the sun at a true elevation (NOAA's approximation)."""
    if elevation > 85:
        return 0.0
    te = math.tan(math.radians(elevation))
    if elevation > 5:
        r = 58.1 / te - 0.07 / te**3 + 0.000086 / te**5
    elif elevation > -0.575:
        r = 1735 + elevation * (-518.2 + elevation * (103.4 + elevation * (-12.79 + elevation * 0.711)))
    else:
        r = -20.772 / te
    return r / 3600


def position(lat: float, lon: float, at: datetime) -> dict[str, float]:
    """Where the sun is at `at` (aware): `elevation` above the horizon as seen (refraction included),
    `true_elevation` without the atmosphere, `azimuth` from the north, clockwise (90 east, 180 south), degrees.
    """
    utc = at.astimezone(UTC)
    decl, eot = declination_and_eot(julian_century(utc))
    minutes = utc.hour * 60 + utc.minute + utc.second / 60 + utc.microsecond / 6e7
    ha = math.radians((minutes + eot + 4 * lon) / 4 - 180)
    latr, declr = math.radians(lat), math.radians(decl)
    cos_z = math.sin(latr) * math.sin(declr) + math.cos(latr) * math.cos(declr) * math.cos(ha)
    true_elevation = 90 - math.degrees(math.acos(max(-1.0, min(1.0, cos_z))))
    azimuth = (
        math.degrees(math.atan2(math.sin(ha), math.cos(ha) * math.sin(latr) - math.tan(declr) * math.cos(latr))) + 180
    ) % 360
    return {
        "elevation": round(true_elevation + refraction(true_elevation), 2),
        "true_elevation": round(true_elevation, 2),
        "azimuth": round(azimuth, 2),
    }


def place(lat: str | float, lon: str | float) -> tuple[float, float]:
    """Latitude and longitude from text ("48.85", "2,35"): ValueError saying what is wrong."""

    def num(v: str | float, what: str, limit: float) -> float:
        text = str(v).strip().replace(",", ".")
        if not text:
            raise ValueError(f"give the {what}")
        try:
            n = float(text)
        except ValueError:
            raise ValueError(f"{what} {str(v)!r} is not a number") from None
        if not math.isfinite(n) or abs(n) > limit:
            raise ValueError(f"{what} {str(v)!r}: between -{limit:g} and {limit:g}")
        return n

    return num(lat, "latitude", 90), num(lon, "longitude", 180)
