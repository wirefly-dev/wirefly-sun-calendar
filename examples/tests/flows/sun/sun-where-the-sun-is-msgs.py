MSGS = [{'time': '2026-06-21T14:00:00+02:00'}]


async def on_message(msg, send):
    """The messages of the check: each one the inject's, with these properties set."""
    for extra in MSGS:
        await send({**msg, **extra})
