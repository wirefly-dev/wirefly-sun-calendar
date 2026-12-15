"""The nodes: Sun events on a fast clock, Sun state at given moments, Day kind on given dates."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError
from wirefly.testing import NodeHarness

import sun_calendar_nodes
from sun_calendar_nodes import NODES, DayKind, SunEvents, SunState

TZ = ZoneInfo("Europe/Paris")
PARIS = {"latitude": "48.8566", "longitude": "2.3522"}


class Clock:
    """A local time that runs `speed` times faster than the real one, from `start`."""

    def __init__(self, start: datetime, speed: float = 1.0) -> None:
        self.start, self.speed, self.real = start, speed, time.monotonic()

    def __call__(self) -> datetime:
        return self.start + timedelta(seconds=(time.monotonic() - self.real) * self.speed)


@pytest.fixture
def clock(monkeypatch):
    """clock(start, speed) sets the nodes' time."""

    def set_(start: datetime, speed: float = 1.0) -> Clock:
        c = Clock(start, speed)
        monkeypatch.setattr(sun_calendar_nodes, "now", c)
        return c

    monkeypatch.setattr(sun_calendar_nodes, "TICK", 0.002)
    return set_


async def until(check, timeout: float = 5.0):
    deadline = time.monotonic() + timeout
    while not (value := check()):
        if time.monotonic() > deadline:
            raise AssertionError("still false")
        await asyncio.sleep(0.005)
    return value


def color(h):
    return (h.status or {}).get("color")


# ---------------------------------------------------------------------------------------------- Sun events


async def test_sun_events_fire_in_order_with_their_time_and_the_sun(clock) -> None:
    clock(datetime(2026, 12, 15, 12, 0, tzinfo=TZ), speed=200_000)  # a day in under half a second
    h = NodeHarness(SunEvents, PARIS)
    await h.start()
    try:
        await until(lambda: len(h.sent) >= 3)
    finally:
        await h.stop()
    msgs = [m for _, m in h.sent[:3]]
    assert [m["payload"] for m in msgs] == ["sunset", "sunrise", "sunset"]
    assert all(m["topic"] == m["payload"] for m in msgs)
    sunset = datetime.fromisoformat(msgs[0]["time"])
    assert sunset.date() == date(2026, 12, 15) and sunset.strftime("%H:%M") in ("16:53", "16:54")
    assert datetime.fromisoformat(msgs[1]["time"]).date() == date(2026, 12, 16)
    assert abs(msgs[0]["sun"]["elevation"] + 0.3) < 0.4 and 200 < msgs[0]["sun"]["azimuth"] < 260
    assert set(msgs[0]["sun"]) == {"elevation", "azimuth"}


async def test_the_status_says_the_next_event(clock) -> None:
    clock(datetime(2026, 12, 15, 12, 0, tzinfo=TZ))
    h = NodeHarness(SunEvents, PARIS)
    await h.start()
    try:
        assert h.status["color"] == "grey" and h.status["text"] in ("next sunset 16:53", "next sunset 16:54")
    finally:
        await h.stop()
    clock(datetime(2026, 12, 15, 20, 0, tzinfo=TZ))
    h = NodeHarness(SunEvents, PARIS)
    await h.start()
    try:
        assert h.status["text"].startswith("next sunrise Wed 08:3")
    finally:
        await h.stop()


@pytest.mark.parametrize(
    ("config", "at", "want"),
    [
        ({"sunrise": False, "sunset": False, "noon": True}, datetime(2026, 6, 21, 6, 0), ("noon", "13:52")),
        ({"sunrise": False, "sunset": False, "dawn": True}, datetime(2026, 6, 21, 6, 0), ("dawn", "05:04")),
        ({"sunrise": False, "sunset": False, "dusk": True}, datetime(2026, 6, 21, 6, 0), ("dusk", "22:40")),
        ({"offset": -30}, datetime(2026, 6, 21, 21, 0), ("sunset", "21:27")),
        ({"offset": 30}, datetime(2026, 6, 21, 5, 50), ("sunrise", "06:16")),
        ({"offset": 30}, datetime(2026, 6, 21, 6, 30), ("sunset", "22:27")),
        # an offset that pushes yesterday's sunset past midnight: it still comes
        ({"offset": 240, "sunrise": False}, datetime(2026, 6, 22, 1, 0), ("sunset", "01:57")),
    ],
)
def test_the_next_event(clock, config, at, want) -> None:
    node = NodeHarness(SunEvents, PARIS | config).node
    event, when = node.next_event(at.replace(tzinfo=TZ))
    assert (event, when.strftime("%H:%M")) == want


def test_the_next_event_is_strictly_after(clock) -> None:
    node = NodeHarness(SunEvents, PARIS).node
    first = node.next_event(datetime(2026, 12, 15, 12, 0, tzinfo=TZ))
    assert node.next_event(first[1])[0] == "sunrise"


async def test_polar_night_has_no_sunrise_and_says_so(clock) -> None:
    clock(datetime(2026, 12, 21, 12, 0, tzinfo=ZoneInfo("Europe/Oslo")))
    h = NodeHarness(SunEvents, {"latitude": "78.22", "longitude": "15.65"})  # Svalbard
    await h.start()
    try:
        assert h.status["text"] == "none of these events in the next 3 days"
        await asyncio.sleep(0.05)
        assert h.sent == []
    finally:
        await h.stop()


@pytest.mark.parametrize(
    ("place", "text"),
    [({}, "give the latitude"), ({"latitude": "48", "longitude": "east"}, "is not a number")],
)
async def test_a_wrong_place_is_red_and_sends_nothing(clock, place, text) -> None:
    clock(datetime(2026, 12, 15, 12, 0, tzinfo=TZ), speed=200_000)
    h = NodeHarness(SunEvents, place)
    await h.start()
    await asyncio.sleep(0.05)
    assert color(h) == "red" and text in h.status["text"] and h.sent == []
    await h.stop()


async def test_no_event_chosen(clock) -> None:
    clock(datetime(2026, 12, 15, 12, 0, tzinfo=TZ), speed=200_000)
    h = NodeHarness(SunEvents, PARIS | {"sunrise": False, "sunset": False})
    await h.start()
    await asyncio.sleep(0.05)
    assert h.status == {"color": "yellow", "text": "no event chosen"} and h.sent == []
    await h.stop()


async def test_a_clock_jump_sends_a_missed_event_once(clock, monkeypatch) -> None:
    c = clock(datetime(2026, 12, 15, 16, 50, tzinfo=TZ))
    h = NodeHarness(SunEvents, PARIS)
    await h.start()
    try:
        await asyncio.sleep(0.02)
        c.start += timedelta(hours=1)  # the machine slept through the sunset
        await until(lambda: h.sent)
        await asyncio.sleep(0.05)
        assert [m["payload"] for _, m in h.sent] == ["sunset"]
    finally:
        await h.stop()


async def test_stopping_stops_the_events(clock) -> None:
    clock(datetime(2026, 12, 15, 12, 0, tzinfo=TZ), speed=200_000)
    h = NodeHarness(SunEvents, PARIS)
    await h.start()
    await until(lambda: h.sent)
    await h.stop()
    n = len(h.sent)
    await asyncio.sleep(0.1)
    assert len(h.sent) == n


def test_sun_events_config() -> None:
    cfg = SunEvents.Config.model_validate({})
    assert (cfg.sunrise, cfg.sunset, cfg.dawn, cfg.noon, cfg.dusk, cfg.offset) == (True, True, False, False, False, 0)
    for bad in ({"offset": 721}, {"offset": -721}, {"offset": "soon"}, {"latitude": "x" * 61}):
        with pytest.raises(ValidationError):
            SunEvents.Config.model_validate(bad)


# ---------------------------------------------------------------------------------------------- Sun state


async def state(config=None, **msg):
    h = NodeHarness(SunState, PARIS | (config or {}))
    await h.start()
    await h.input(msg)
    assert len(h.sent) == 1
    return h, h.sent[0]


@pytest.mark.parametrize(
    ("at", "out", "day"),
    [
        ("2026-12-15T12:00:00+01:00", 0, True),
        ("2026-12-15T08:30:00+01:00", 1, False),  # before sunrise
        ("2026-12-15T08:45:00+01:00", 0, True),
        ("2026-12-15T17:00:00+01:00", 1, False),
        ("2026-12-15T23:00:00+01:00", 1, False),
    ],
)
async def test_day_or_night(at, out, day) -> None:
    h, (port, msg) = await state(time=at)
    assert port == out and msg["sun"]["day"] is day
    assert h.status["color"] == ("yellow" if day else "blue")
    assert h.status["text"].startswith("day · sun " if day else "night · sun ")
    assert "sunset 16:5" in h.status["text"]


async def test_what_msg_sun_carries() -> None:
    _, (_, msg) = await state(time="2026-06-21T14:00:00+02:00", payload="keep")
    sun = msg["sun"]
    assert msg["payload"] == "keep"
    assert set(sun) == {"day", "elevation", "azimuth", "dawn", "sunrise", "noon", "sunset", "dusk"}
    assert abs(sun["elevation"] - 64.55) < 0.1 and abs(sun["azimuth"] - 184.05) < 0.2
    assert sun["sunrise"].startswith("2026-06-21T05:4") and sun["sunrise"].endswith("+02:00")
    json.dumps(sun)


async def test_dawn_to_dusk_includes_the_twilight() -> None:
    at = "2026-12-15T08:20:00+01:00"  # after dawn (08:00), before sunrise (08:37)
    assert (await state(time=at))[1][0] == 1
    assert (await state({"day_is": "dawn to dusk"}, time=at))[1][0] == 0


async def test_an_offset_shortens_the_day() -> None:
    at = "2026-12-15T09:00:00+01:00"  # 22 minutes after sunrise
    assert (await state(time=at))[1][0] == 0
    assert (await state({"offset": 30}, time=at))[1][0] == 1
    assert (await state({"offset": -30}, time="2026-12-15T08:10:00+01:00"))[1][0] == 0  # longer


async def test_times_in_ms_and_naive_and_now(clock) -> None:
    ms = int(datetime(2026, 12, 15, 12, 0, tzinfo=TZ).timestamp() * 1000)
    assert (await state(time=ms))[1][0] == 0
    assert (await state(time="2026-12-15T12:00:00"))[1][1]["sun"]["noon"] is not None  # naive: local time
    clock(datetime(2026, 12, 15, 23, 0, tzinfo=TZ))
    assert (await state())[1][0] == 1


async def test_polar_day_is_all_day() -> None:
    svalbard = {"latitude": "78.22", "longitude": "15.65"}
    _, (port, msg) = await state(svalbard, time="2026-06-21T02:00:00+02:00")
    assert port == 0 and msg["sun"]["sunrise"] is None and msg["sun"]["sunset"] is None
    _, (port, _) = await state(svalbard | {"offset": 60}, time="2026-12-21T12:00:00+01:00")
    assert port == 1


@pytest.mark.parametrize("bad", ["soon", "2026-13-01T00:00", [1], {"a": 1}, 1e30, True])
async def test_a_wrong_time_is_an_error(bad) -> None:
    h = NodeHarness(SunState, PARIS)
    await h.start()
    with pytest.raises(ValueError, match="is not a time"):
        await h.input({"time": bad})
    assert color(h) == "red" and h.sent == []


async def test_a_wrong_place_is_an_error() -> None:
    h = NodeHarness(SunState, {"latitude": "100", "longitude": "0"})
    await h.start()
    assert color(h) == "red"
    with pytest.raises(ValueError, match="between -90 and 90"):
        await h.input({})
    assert h.sent == []


@settings(max_examples=200, deadline=None)
@given(
    st.floats(-89, 89),
    st.floats(-180, 180),
    st.datetimes(datetime(1990, 1, 1), datetime(2060, 1, 1)),
    st.sampled_from(["sunrise to sunset", "dawn to dusk"]),
    st.integers(-720, 720),
)
async def test_fuzz_sun_state(lat, lon, at, day_is, offset) -> None:
    h = NodeHarness(SunState, {"latitude": str(lat), "longitude": str(lon), "day_is": day_is, "offset": offset})
    await h.start()
    await h.input({"time": at.replace(tzinfo=TZ).isoformat()})
    ((port, msg),) = h.sent
    assert port == (0 if msg["sun"]["day"] else 1)
    json.dumps(msg["sun"], allow_nan=False)


# ---------------------------------------------------------------------------------------------- Day kind


async def kind(config=None, **msg):
    h = NodeHarness(DayKind, config or {})
    await h.start()
    await h.input(msg)
    ((port, out),) = h.sent
    return h, port, out


@pytest.mark.parametrize(
    ("day", "weekend", "holiday", "workday"),
    [
        ("2026-12-15", False, None, True),  # a Tuesday
        ("2026-12-19", True, None, False),  # a Saturday
        ("2026-12-25", False, "Noël", False),  # a Friday
        ("2026-11-01", True, "Toussaint", False),  # a Sunday
        ("2026-07-14", False, "Fête nationale", False),
    ],
)
async def test_the_day(day, weekend, holiday, workday) -> None:
    _, _, msg = await kind(date=day)
    d = msg["day"]
    assert (d["weekend"], d["holiday"], d["workday"], d["date"]) == (weekend, holiday, workday, day)
    assert d["weekday"] == date.fromisoformat(day).strftime("%A")


@pytest.mark.parametrize(
    ("pass_on", "day", "port"),
    [
        ("workday", "2026-12-15", 0),
        ("workday", "2026-12-25", 1),
        ("weekend", "2026-12-19", 0),
        ("weekend", "2026-12-25", 1),
        ("holiday", "2026-12-25", 0),
        ("holiday", "2026-12-19", 1),
        ("day off", "2026-12-19", 0),
        ("day off", "2026-12-25", 0),
        ("day off", "2026-12-15", 1),
    ],
)
async def test_pass_on(pass_on, day, port) -> None:
    assert (await kind({"pass_on": pass_on}, date=day))[1] == port


async def test_regions_countries_and_languages() -> None:
    assert (await kind(date="2026-12-26"))[2]["day"]["holiday"] is None
    assert (await kind({"region": "57"}, date="2026-12-26"))[2]["day"]["holiday"] == "Saint-Étienne"
    assert (await kind({"language": "en_US"}, date="2026-05-01"))[2]["day"]["holiday"] == "Labor Day"
    assert (await kind(date="2026-05-01"))[2]["day"]["holiday"] == "Fête du Travail"  # whatever LANG says
    assert (await kind({"country": " de "}, date="2026-10-03"))[2]["day"]["holiday"] == "Tag der Deutschen Einheit"
    assert (await kind({"country": "US"}, date="2026-07-04"))[2]["day"]["weekend"] is True


async def test_a_country_with_another_weekend() -> None:
    _, _, msg = await kind({"country": "AE"}, date="2026-12-19")  # Saturday: weekend in the Emirates too
    assert msg["day"]["weekend"] is True
    _, _, msg = await kind({"country": "IL"}, date="2026-12-18")  # Friday in Israel
    assert msg["day"]["weekend"] is True


async def test_the_status_says_today(clock) -> None:
    clock(datetime(2026, 12, 25, 9, 0, tzinfo=TZ))
    h = NodeHarness(DayKind, {})
    await h.start()
    assert h.status == {"color": "blue", "text": "holiday: Noël"}
    clock(datetime(2026, 12, 19, 9, 0, tzinfo=TZ))
    h = NodeHarness(DayKind, {})
    await h.start()
    assert h.status == {"color": "grey", "text": "weekend"}
    await h.input({"date": "2026-12-15"})  # another day: the status keeps today
    assert h.status["text"] == "weekend"
    await h.input({})
    assert h.status["text"] == "weekend"


@pytest.mark.parametrize(
    ("config", "text"),
    [({"country": "XX"}, "country 'XX' is not known"), ({"region": "ZZZ"}, "region 'ZZZ' is not known for FR")],
)
async def test_unknown_country_or_region(config, text) -> None:
    h = NodeHarness(DayKind, config)
    await h.start()
    assert color(h) == "red" and text in h.status["text"]
    with pytest.raises(ValueError, match=text):
        await h.input({})
    assert h.sent == []


@pytest.mark.parametrize("bad", ["soon", "2026-02-30", "15/12/2026", [2026], {"y": 1}])
async def test_a_wrong_date(bad) -> None:
    h = NodeHarness(DayKind, {})
    await h.start()
    with pytest.raises(ValueError, match="is not a date"):
        await h.input({"date": bad})
    assert color(h) == "red" and h.sent == []


@settings(max_examples=200, deadline=None)
@given(st.dates(date(1950, 1, 1), date(2100, 12, 31)), st.sampled_from(["FR", "DE", "US", "GB", "JP", "BR", "AE"]))
async def test_fuzz_day_kind(day, country) -> None:
    _, port, msg = await kind({"country": country}, date=day.isoformat())
    d = msg["day"]
    assert d["workday"] == (not d["weekend"] and d["holiday"] is None)
    assert port == (0 if d["workday"] else 1)
    json.dumps(d)


# ---------------------------------------------------------------------------------------------- every node


def test_the_node_list() -> None:
    assert [c.type for c in NODES] == ["sun-events", "sun-state", "day-kind"]
    for cls in NODES:
        assert cls.category == "time" and cls.__doc__ and "### " in cls.__doc__
        first = cls.__doc__.split("\n")[0]
        assert first.endswith(".") and len(first) <= 90, first
        cls.Config.model_validate({})
        json.dumps(cls.Config.model_json_schema())
        assert len(cls.output_labels) == cls.outputs
