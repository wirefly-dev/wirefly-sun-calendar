MSGS = [{'date': '2026-12-19'}, {'date': '2026-12-25'}, {'date': '2026-12-15'}]


async def on_message(msg, send):
    """The messages of the check: each one the inject's, with these properties set."""
    for extra in MSGS:
        await send({**msg, **extra})
