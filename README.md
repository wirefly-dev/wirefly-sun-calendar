# Wirefly — Sun & calendar

Sun and calendar nodes for Wirefly. **Sun events** sends a message at dawn, sunrise, noon, sunset or dusk.
**Sun state** tells whether it is day or night and where the sun is. **Day kind** sorts messages by workday,
weekend or public holiday, for about 200 countries and their regions. To light the outside at sunset, open the
shutters half an hour after sunrise, or wake up only on workdays.

The sun is computed by the pack itself, with no network and no account (the NOAA solar calculator's formulas).
That puts it within about a minute of other calculators at mid-latitudes, and a few minutes near the polar
circles. The holidays come from the Python library [holidays](https://pypi.org/project/holidays/), installed
with the pack.

## Install

In Wirefly: **Manage palette** › **Install**, then either pick **Sun & calendar** in the catalogue, or choose
*From git* and give this repository's address, `https://github.com/wirefly-dev/wirefly-sun-calendar` (a path to a
local clone works too). Then **Preview**.

Wirefly reads `wirefly-pack.toml` and shows every check it made: the Wirefly version it needs (0.17 or later), the
node file, and the Python package it installs (holidays). The nodes appear in the palette's **Time** category.

## Use

Give the place once for every node of a tab. Add an **Env** node (scope *This page*) with `LATITUDE` and
`LONGITUDE` in degrees, north and east positive (`48.8566`, `2.3522`). Then write `${LATITUDE}` and
`${LONGITUDE}` in the sun nodes.

| Node | In | Out |
| --- | --- | --- |
| Sun events | nothing: it sends by itself | at each event chosen (dawn, sunrise, noon, sunset, dusk), with an offset in minutes: `payload` the event, `time`, `sun` `{elevation, azimuth}` |
| Sun state | any message; `msg.time` for another moment | output 1 by day, 2 by night; `msg.sun`: `day`, `elevation`, `azimuth`, and the day's `dawn` … `dusk` |
| Day kind | any message; `msg.date` (`YYYY-MM-DD`) for another day | output 1 when the day is what **Pass on** asks (workday, weekend, holiday, day off), 2 otherwise; `msg.day`: `weekday`, `weekend`, `holiday` (its name), `workday` |

Dawn and dusk are the civil twilight: the sun 6° below the horizon. Some events do not happen on some days, and
those days are skipped: there is no sunrise in a polar night, and no dusk in June in Stockholm.

**Day kind** takes a **Country** (ISO code, `FR` by default) and an optional **Region** with its own holidays:
`57` for Moselle (Good Friday and Saint Stephen's Day), `BY` for Bavaria, `CA` for California… The holidays' names are in the country's
language (*Noël* in France), whatever the server's; **Language** asks for another one (`en_US`). The weekend is the country's own.

A wrong place, time, date or country is the node's error, for a Catch node. The status says what is wrong.

## Example flows

`examples/sun-calendar.yaml` has three parts:

- a message 15 minutes before sunset;
- a 7:00 message that goes through only on workdays;
- day or night every 10 minutes.

After installing the pack, copy it into the project's `flows/` folder and restart Wirefly:

```bash
cp examples/sun-calendar.yaml <project>/flows/
```

## Test flows

`examples/tests` is a Wirefly project that checks Sun state and Day kind at given moments and dates (Paris,
Svalbard, French holidays, Moselle). It needs no network and no settings. **All tests** turns green on the
**Tests** page when the 16 checks pass, which takes a second.

Sun events is not in it, because its messages wait for the sun. `tests/test_nodes.py` runs it on a fast clock
instead.

```bash
cp -r examples/tests/{flows,dashboard.yaml,wirefly.yaml} <project>/   # an empty project: they replace its flows
```

## Development

```bash
uv sync                 # Wirefly (../wirefly/backend, editable), holidays, pytest, hypothesis, astral
uv run wirefly pack check   # the checks Manage palette runs before installing: https://wirefly.dev/nodes/pack-checks/
uv run ruff check . && uv run ruff format --check .   # lint, as the CI
uv run pytest           # WIREFLY_OFFLINE=1 skips the install-as-a-pack test (it needs PyPI)
uv run python scripts/build_test_flows.py   # writes examples/tests again after a change of its checks
```

The tests compare the sun with astral, another implementation, and fuzz it anywhere on Earth: at each event
found, the sun must be at that event's depth.

The CI (`.github/workflows/ci.yml`) runs ruff, `wirefly pack check --head` and the tests against the newest
Wirefly release. It runs on every push and every Monday. To test another Wirefly tag or branch, use Actions ›
CI › Run workflow.

The pack is what `wirefly-pack.toml` names:

- the node file at the root (`sun_calendar_nodes.py`);
- the package `wirefly_sun_calendar/`, which holds the sun's calculation and no node;
- the Python dependency, holidays.

`pyproject.toml`, `scripts/` and `tests/` are for development only.
