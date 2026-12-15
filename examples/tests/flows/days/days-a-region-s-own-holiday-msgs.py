MSGS = [{'date': '2026-04-03'}, {'date': '2026-12-26'}]


async def on_message(msg, send):
    """The messages of the check: each one the inject's, with these properties set."""
    for extra in MSGS:
        await send({**msg, **extra})
