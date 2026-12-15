"""Sun & calendar: the sun's events and position for a place (computed here, no network), and the kind of day.

Sun events sends a message at dawn, sunrise, noon, sunset or dusk (with an offset); Sun state says whether
it is day or night and where the sun is; Day kind sorts messages by workday, weekend or public holiday.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from typing import Any, ClassVar, Literal

import holidays
from wirefly.node import Field, Msg, Node, SendFn

from wirefly_sun_calendar.sun import EVENTS, events_on, place, position

TICK = 30.0  # seconds between looks at the wall clock while waiting (a suspended machine catches up)
LOOKAHEAD = 3  # days searched for the next event (polar nights have none: the node says so)
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def now() -> datetime:
    """The local time, aware. Tests replace it."""
    return datetime.now().astimezone()


def place_fields() -> tuple[Any, Any]:
    return (
        Field(default="", title="Latitude", max_length=60, hint="e.g. 48.8566 (north positive), or ${LATITUDE}"),
        Field(default="", title="Longitude", max_length=60, hint="e.g. 2.3522 (east positive), or ${LONGITUDE}"),
    )


def stamp(at: datetime | None) -> str | None:
    return at.isoformat() if at else None


def hm(at: datetime, today: date) -> str:
    """`17:02` today, `Wed 07:30` another day."""
    return at.strftime("%H:%M") if at.date() == today else f"{DAY_NAMES[at.weekday()][:3]} {at:%H:%M}"


class SunEvents(Node):
    """Sends a message each day at dawn, sunrise, noon, sunset or dusk, with an optional offset.

    The times are computed for the place you give, here, without a network: to light the outside at
    sunset, close the shutters at dusk, or open them 30 minutes after sunrise.

    ### Outputs
    - **Event** — `payload` and `topic` the event (`"sunset"`), `time` when it happened (ISO 8601, local
      time; with the offset), `sun` where the sun is then: `{"elevation", "azimuth"}` in degrees.

    ### Configuration
    - **Latitude**, **Longitude** — the place, in degrees (north and east positive): `48.8566`, `2.3522`.
      `${LATITUDE}` reads it from an Env node, to give it once for every node.
    - **Dawn**, **Sunrise**, **Noon**, **Sunset**, **Dusk** — the events that send a message. Sunrise and
      sunset by default. Dawn and dusk are the civil twilight: the sun 6° below the horizon, the light
      enough to see outside.
    - **Offset (min)** — minutes added to each event: `-30` is half an hour before. Default `0`.

    ### Details
    - Status: the next event, `next sunset 17:02` (grey); red when the place is missing or wrong.
    - An event that does not happen on a day is skipped that day: no sunset in a polar summer, no dusk in
      June up north (the twilight lasts all night).
    - Within about a minute of the official times at mid-latitudes, a few minutes near the polar circles.
    - The time is the server's: a changed clock or a machine waking up sends the events missed meanwhile once.
    """

    type = "sun-events"
    label = "Sun events"
    category = "time"
    icon = "sunrise"
    inputs = 0
    outputs = 1
    output_labels: ClassVar[list[str]] = ["event"]

    class Config(Node.Config):
        latitude: str = place_fields()[0]
        longitude: str = place_fields()[1]
        dawn: bool = Field(default=False, title="Dawn")
        sunrise: bool = Field(default=True, title="Sunrise")
        noon: bool = Field(default=False, title="Noon")
        sunset: bool = Field(default=True, title="Sunset")
        dusk: bool = Field(default=False, title="Dusk")
        offset: int = Field(default=0, ge=-720, le=720, title="Offset (min)")

    def chosen(self) -> list[str]:
        return [e for e in EVENTS if getattr(self.config, e)]

    def next_event(self, after: datetime) -> tuple[str, datetime] | None:
        """The first chosen event strictly after `after` (offset included), within LOOKAHEAD days."""
        lat, lon = place(self.config.latitude, self.config.longitude)
        shift = timedelta(minutes=self.config.offset)
        start = (after - shift).date() - timedelta(days=1)
        found: list[tuple[datetime, str]] = []
        for i in range(LOOKAHEAD + 2):
            day = events_on(lat, lon, start + timedelta(days=i), after.tzinfo)
            found += [(at + shift, e) for e, at in day.items() if at is not None and e in self.chosen()]
            later = sorted(f for f in found if f[0] > after)
            if later and i >= 1:
                return later[0][1], later[0][0]
        return None

    async def on_start(self) -> None:
        try:
            place(self.config.latitude, self.config.longitude)
        except ValueError as exc:
            self.status("red", str(exc))
            return
        if not self.chosen():
            self.status("yellow", "no event chosen")
            return
        self._show(self.next_event(now()), now())
        self.create_task(self._run())

    def _show(self, nxt: tuple[str, datetime] | None, at: datetime) -> None:
        if nxt is None:
            self.status("grey", f"none of these events in the next {LOOKAHEAD} days")
        else:
            self.status("grey", f"next {nxt[0]} {hm(nxt[1], at.date())}")

    async def _run(self) -> None:
        last = now()
        while True:
            nxt = self.next_event(last)
            self._show(nxt, now())
            if nxt is None:  # polar night or day: look again later
                await asyncio.sleep(TICK * 20)
                last = now()
                continue
            event, at = nxt
            while (left := at.timestamp() - now().timestamp()) > 0:
                await asyncio.sleep(min(left, TICK))
            last = at
            lat, lon = place(self.config.latitude, self.config.longitude)
            msg = self.new_message(event, event)
            msg["time"] = at.isoformat()
            msg["sun"] = {k: v for k, v in position(lat, lon, at).items() if k != "true_elevation"}
            await self.send(msg)


class SunState(Node):
    """Tells whether it is day or night, where the sun is, and today's sunrise and sunset.

    ### Inputs
    - Any message asks. `msg.time` (ISO 8601 or ms since 1970) asks for another moment than now.

    ### Outputs
    1. **Day** — the message, when the sun is up (see **Day is**).
    2. **Night** — the message, otherwise.

    Both carry `msg.sun`: `day` (true or false), `elevation` (degrees above the horizon, as seen) and
    `azimuth` (from the north, clockwise: 90 east, 180 south), and the day's `dawn`, `sunrise`, `noon`,
    `sunset`, `dusk` (ISO 8601, local time; `null` when it does not happen that day).

    ### Configuration
    - **Latitude**, **Longitude** — the place, in degrees (north and east positive). `${LATITUDE}` reads an
      Env node.
    - **Day is** — `sunrise to sunset` (default) or `dawn to dusk` (civil twilight included).
    - **Offset (min)** — moves the start and the end of the day: `30` starts it 30 minutes after sunrise and
      ends it 30 minutes before sunset. Default `0`.

    ### Details
    - Day and night follow the sun's height, so a polar day is all day and a polar night all night.
    - A wrong place, or a `msg.time` that is not a time, is an error, for a Catch node.
    """

    type = "sun-state"
    label = "Sun state"
    category = "time"
    icon = "sun"
    inputs = 1
    outputs = 2
    output_labels: ClassVar[list[str]] = ["day", "night"]

    class Config(Node.Config):
        latitude: str = place_fields()[0]
        longitude: str = place_fields()[1]
        day_is: Literal["sunrise to sunset", "dawn to dusk"] = Field(default="sunrise to sunset", title="Day is")
        offset: int = Field(default=0, ge=-720, le=720, title="Offset (min)")

    async def on_start(self) -> None:
        try:
            place(self.config.latitude, self.config.longitude)
        except ValueError as exc:
            self.status("red", str(exc))

    @staticmethod
    def moment(msg: Msg) -> datetime:
        given = msg.get("time")
        if given is None or given == "":
            return now()
        if isinstance(given, (int, float)) and not isinstance(given, bool):
            try:
                return datetime.fromtimestamp(given / 1000).astimezone()
            except (ValueError, OverflowError, OSError):
                raise ValueError(f"msg.time {given!r} is not a time") from None
        try:
            at = datetime.fromisoformat(str(given))
        except ValueError:
            raise ValueError(f"msg.time {given!r} is not a time (ISO 8601 or ms since 1970)") from None
        return at.astimezone() if at.tzinfo is None else at

    async def on_message(self, msg: Msg, send: SendFn) -> None:
        try:
            lat, lon = place(self.config.latitude, self.config.longitude)
            at = self.moment(msg)
        except ValueError as exc:
            self.status("red", str(exc))
            raise
        pos = position(lat, lon, at)
        events = events_on(lat, lon, at.date(), at.tzinfo)
        depth = 0.833 if self.config.day_is == "sunrise to sunset" else 6.0
        shift = timedelta(minutes=self.config.offset)
        start, end = ("sunrise", "sunset") if depth < 1 else ("dawn", "dusk")
        if self.config.offset and events[start] and events[end]:
            day = events[start] + shift <= at < events[end] - shift
        else:
            day = pos["true_elevation"] > -depth
        msg["sun"] = {
            "day": day,
            "elevation": pos["elevation"],
            "azimuth": pos["azimuth"],
            **{e: stamp(t) for e, t in events.items()},
        }
        sunset = events["sunset"]
        self.status(
            "yellow" if day else "blue",
            f"{'day' if day else 'night'} · sun {pos['elevation']:.0f}°"
            + (f" · sunset {sunset:%H:%M}" if sunset else ""),
        )
        await send([msg, None] if day else [None, msg])


class DayKind(Node):
    """Sorts messages by the kind of day: workday, weekend or public holiday.

    The public holidays of about 200 countries and their regions, without a network.

    ### Inputs
    - Any message. `msg.date` (`YYYY-MM-DD`) asks about another day than today.

    ### Outputs
    1. **Yes** — the message, when the day is what **Pass on** asks.
    2. **No** — the message, otherwise.

    Both carry `msg.day`: `date`, `weekday` (`"Monday"`), `weekend`, `holiday` (its name, or `null`),
    `workday` (neither weekend nor holiday).

    ### Configuration
    - **Country** — its ISO code: `FR` (default), `BE`, `CH`, `DE`, `US`, `GB`…
    - **Region** — a part of the country with its own holidays, as the holidays library names it: `57`
      (Moselle, for France: Good Friday and Saint Stephen's Day), `BY` (Bavaria), `CA` (California)…
      Empty (default): the whole country.
    - **Language** — of the holidays' names: `en_US`, `fr`… Empty (default): the country's own, whatever
      the server's (`Noël` in France).
    - **Pass on** — `workday` (default), `weekend`, `holiday`, or `day off` (weekend or holiday).

    ### Details
    - The weekend is the country's (Saturday and Sunday in most; Friday and Saturday in some).
    - Holidays come from the Python library holidays, installed with the pack: no network.
    - Status: today's kind, `workday` or `holiday: Noël`; red with a country or region it
      does not know.
    """

    type = "day-kind"
    label = "Day kind"
    category = "time"
    icon = "calendar-days"
    inputs = 1
    outputs = 2
    output_labels: ClassVar[list[str]] = ["yes", "no"]

    class Config(Node.Config):
        country: str = Field(default="FR", title="Country", max_length=10)
        region: str = Field(default="", title="Region", max_length=20)
        language: str = Field(default="", title="Language", max_length=20)
        pass_on: Literal["workday", "weekend", "holiday", "day off"] = Field(default="workday", title="Pass on")

    _calendar: Any = None

    def calendar(self) -> Any:
        """The holidays of the country (and region): ValueError naming what is not known."""
        if self._calendar is None:
            c = self.config
            country, region = c.country.strip().upper(), c.region.strip() or None
            if country not in holidays.list_supported_countries():
                raise ValueError(f"country {c.country!r} is not known (an ISO code: FR, DE, US…)")
            try:
                cal = holidays.country_holidays(country, subdiv=region)
            except NotImplementedError:
                raise ValueError(f"region {c.region!r} is not known for {country}") from None
            # the library's own default follows the machine's locale: the country's language, whatever the server
            language = c.language.strip() or cal.default_language
            self._calendar = holidays.country_holidays(country, subdiv=region, language=language)
        return self._calendar

    def describe_day(self, day: date) -> dict[str, Any]:
        cal = self.calendar()
        weekend = day.weekday() in cal.weekend
        name = cal.get(day)
        return {
            "date": day.isoformat(),
            "weekday": DAY_NAMES[day.weekday()],
            "weekend": weekend,
            "holiday": name,
            "workday": not weekend and name is None,
        }

    async def on_start(self) -> None:
        try:
            self._show(self.describe_day(now().date()))
        except ValueError as exc:
            self.status("red", str(exc))

    def _show(self, d: dict[str, Any]) -> None:
        if d["holiday"]:
            self.status("blue", f"holiday: {d['holiday']}"[:120])
        else:
            self.status("grey", "weekend" if d["weekend"] else "workday")

    @staticmethod
    def day_of(msg: Msg) -> date:
        given = msg.get("date")
        if given is None or given == "":
            return now().date()
        try:
            return date.fromisoformat(str(given))
        except ValueError:
            raise ValueError(f"msg.date {given!r} is not a date (YYYY-MM-DD)") from None

    async def on_message(self, msg: Msg, send: SendFn) -> None:
        try:
            day = self.day_of(msg)
            d = self.describe_day(day)
        except ValueError as exc:
            self.status("red", str(exc))
            raise
        if day == now().date():
            self._show(d)
        wanted = {
            "workday": d["workday"],
            "weekend": d["weekend"],
            "holiday": d["holiday"] is not None,
            "day off": not d["workday"],
        }[self.config.pass_on]
        msg["day"] = d
        await send([msg, None] if wanted else [None, msg])


NODES = [SunEvents, SunState, DayKind]
