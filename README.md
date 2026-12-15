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

## Nodes

The sun nodes need the place: a latitude and a longitude in degrees, north and east positive (`48.8566`,
`2.3522`). To give it once for every node of a tab, add an **Env** node (scope *This page*) with `LATITUDE` and
`LONGITUDE`, then write `${LATITUDE}` and `${LONGITUDE}` in the nodes.

A wrong place, time, date or country is the node's error, for a Catch node, and its status says what is wrong.

### Sun events

![Sun events: a message 15 minutes before sunset, and its settings](docs/nodes/sun-events.png)

Sends a message by itself at the moments of the day you tick: **Dawn**, **Sunrise**, **Noon** (the sun at its
highest), **Sunset**, **Dusk**. **Offset** moves them all by up to 12 hours, in minutes: `-15` sends 15 minutes
before, `30` half an hour after. The status shows the next one.

It has no input. Each message carries:

- `payload` and `topic`: the event (`sunset`);
- `time`: when it happens (ISO, with the offset);
- `sun`: the sun's `elevation` and `azimuth` at that moment, in degrees.

Dawn and dusk are the civil twilight: the sun 6° below the horizon. An event that does not happen on a day is
skipped that day: there is no sunrise in a polar night, and no dusk in June in Stockholm.

### Sun state

![Sun state: day or night every 10 minutes](docs/nodes/sun-state.png)

Tells, for each message it gets, whether it is day or night: output 1 by day, output 2 by night. **Day is**
chooses what counts as day: from sunrise to sunset, or from dawn to dusk (the twilight included). **Offset (min)**
shortens the day at both ends: `30` starts it 30 minutes after sunrise and ends it 30 minutes before sunset.

It looks at the current time, or at `msg.time` (ISO text, or milliseconds) to ask about another moment. It adds
`msg.sun`:

- `day`: true or false;
- `elevation` (above the horizon) and `azimuth` (from the north, clockwise: 90 east, 180 south), in degrees;
- the day's `dawn`, `sunrise`, `noon`, `sunset` and `dusk`.

The status shows the answer, the sun's elevation and today's sunset.

### Day kind

![Day kind: a 7:00 message that goes on only on workdays](docs/nodes/day-kind.png)

Sorts messages by the kind of day: output 1 when the day is what **Pass on** asks, output 2 otherwise. **Pass
on** is one of:

- *workday*: neither the weekend nor a public holiday;
- *weekend*: the country's own weekend;
- *holiday*: a public holiday;
- *day off*: the weekend or a holiday.

**Country** is an ISO code (`FR` by default), about 200 of them. **Region** adds a region's own holidays: `57`
for Moselle (Good Friday and Saint Stephen's Day), `BY` for Bavaria, `CA` for California… The holidays' names
are in the country's language (*Noël* in France), whatever the server's; **Language** asks for another one
(`en_US`).

It looks at today, or at `msg.date` (`YYYY-MM-DD`) to ask about another day. It adds `msg.day`: `weekday`,
`weekend`, `holiday` (its name, or nothing) and `workday`. The status shows the kind of day, and the holiday's
name.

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
