import asyncio


def new_event_loop() -> asyncio.AbstractEventLoop:
    # psycopg async cannot use ProactorEventLoop, which uvicorn defaults to on Windows.
    return asyncio.SelectorEventLoop()
