"""A burst of requests waits its turn; it must not lock the server up."""

import asyncio
import inspect
import time

import httpx
from fastapi import FastAPI
from pydantic import BaseModel
from sqlmodel import text

from app import db, main


class Answer(BaseModel):
    ok: bool


def burst(app: FastAPI, path: str, count: int) -> list[int]:
    async def send() -> list[int]:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            answers = await asyncio.gather(*(client.get(path) for _ in range(count)))
        return [answer.status_code for answer in answers]

    return asyncio.run(send())


def test_more_requests_than_threads_all_get_an_answer(tmp_path, monkeypatch):
    # FastAPI has 40 threads, and needs one more turn on a thread to check the answer
    # while the request still holds its connection. With 15 shared connections, 60
    # requests at once used to stop for 30 seconds, and then some failed with 500.
    engine = db.make_engine(f"sqlite:///{tmp_path / 'burst.db'}")
    monkeypatch.setattr(db, "engine", engine)
    app = FastAPI()

    @app.get("/slow", response_model=Answer)
    def slow(session: db.SessionDep) -> Answer:
        session.execute(text("SELECT 1"))
        time.sleep(0.1)
        return Answer(ok=True)

    started = time.perf_counter()
    assert burst(app, "/slow", 60) == [200] * 60
    assert time.perf_counter() - started < 10


def test_health_answers_without_a_free_thread():
    # A host asks /health all the time and restarts a server that does not answer.
    assert inspect.iscoroutinefunction(main.health)
