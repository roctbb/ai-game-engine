from threading import Lock
from time import time

from sqlalchemy import JSON, Float, Index, String, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from shared.db.base import Base

# Up to 85 seconds in the queue, 115 for GeekClass, plus connection and persistence.
JOB_LIFETIME_SECONDS = 220


def _excerpt(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    # Keep both the topic and the closing question or next check.
    tail = limit // 3
    return text[: limit - tail - 5].rstrip() + " […] " + text[-tail:].lstrip()


def prompt_history(history: list[dict], local: list[dict]) -> list[dict]:
    """Keep recent follow-ups intact without shortening the stored conversation."""
    local = [row for row in local if row.get("kind") != "off_topic"]
    local_ids = {row["request_id"] for row in local}
    recent_ids = {row["request_id"] for row in local[-3:]}
    previous = []
    for row in history:
        if row.get("kind") == "off_topic":
            continue
        item = {
            key: row.get(key)
            for key in ("slot", "character", "question", "answer", "example", "kind", "tick")
        }
        item["same_chat"] = row["request_id"] in local_ids
        if row["request_id"] not in recent_ids:
            item["question"] = _excerpt(row["question"], 200)
            item["answer"] = _excerpt(row["answer"], 320)
        previous.append(item)
    return previous


class TutorTurn(Base):
    __tablename__ = "arena_tutor_turns"
    __table_args__ = (
        Index("tutor_student_game", "subject", "game_id", "id"),
        Index("tutor_lobby", "lobby_id", "id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    subject: Mapped[str] = mapped_column(String(280))
    game_id: Mapped[str] = mapped_column(String(64))
    lobby_id: Mapped[str | None] = mapped_column(String(64))
    data: Mapped[dict] = mapped_column(JSON)


class TutorJob(Base):
    __tablename__ = "arena_tutor_jobs"

    subject: Mapped[str] = mapped_column(String(280), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36))
    started: Mapped[float] = mapped_column(Float)
    data: Mapped[dict] = mapped_column(JSON)


class TutorHistory:
    def __init__(self, sessions):
        self.sessions = sessions
        self.memory: list[TutorTurn] = []

        self.jobs = {}
        self.lock = Lock()

    def start(self, subject, data):
        job = TutorJob(subject=subject, request_id=data["request_id"], started=time(), data=data)
        if self.sessions is None:
            with self.lock:
                other = self.jobs.get(subject)
                if other and other.started > time() - JOB_LIFETIME_SECONDS:
                    return False
                self.jobs[subject] = job
                return True
        try:
            with self.sessions.begin() as db:
                db.execute(
                    delete(TutorJob).where(
                        TutorJob.subject == subject,
                        TutorJob.started <= time() - JOB_LIFETIME_SECONDS,
                    )
                )
                db.add(job)
            return True
        except IntegrityError:
            return False

    def job(self, subject, game_id, lobby_id):
        if self.sessions is None:
            job = self.jobs.get(subject)
        else:
            with self.sessions() as db:
                job = db.get(TutorJob, subject)
        if not job or job.data["game_id"] != game_id or job.data["lobby_id"] != lobby_id:
            return None
        if job.started and job.started <= time() - JOB_LIFETIME_SECONDS:
            return job.data | {"error": "Ответ не получен вовремя. Повтори вопрос."}
        return job.data

    def finish(self, subject, data, error=None):
        key = data["request_id"]
        if self.sessions is None:
            with self.lock:
                if subject in self.jobs and self.jobs[subject].request_id == key:
                    if error:
                        self.jobs[subject] = TutorJob(
                            request_id=key, started=0, data=data | {"error": error}
                        )
                    else:
                        del self.jobs[subject]
            return
        with self.sessions.begin() as db:
            where = (TutorJob.subject == subject, TutorJob.request_id == key)
            db.execute(
                update(TutorJob).where(*where).values(started=0, data=data | {"error": error})
                if error
                else delete(TutorJob).where(*where)
            )

    def add(self, subject, game_id, lobby_id, data):
        turn = TutorTurn(subject=subject, game_id=game_id, lobby_id=lobby_id, data=data)
        if self.sessions is None:
            self.memory.append(turn)
        else:
            with self.sessions.begin() as db:
                db.add(turn)

    def recent(self, limit=15, **scope):
        if self.sessions is None:
            return [
                r.data for r in self.memory if all(getattr(r, k) == v for k, v in scope.items())
            ][-limit:]
        query = select(TutorTurn.data).filter_by(**scope).order_by(TutorTurn.id.desc()).limit(limit)
        with self.sessions() as db:
            return list(reversed(db.scalars(query).all()))
