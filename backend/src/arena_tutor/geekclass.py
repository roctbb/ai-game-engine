import hashlib
import hmac
import json
import time

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator

from shared.config.settings import settings
from shared.kernel import ExternalServiceError, InvariantViolationError


class Edit(BaseModel):
    start: int = Field(strict=True, ge=1, le=16002)
    end: int = Field(strict=True, ge=0, le=16001)


class Answer(BaseModel):
    answer: str = Field(min_length=1, max_length=2600)
    line: int | None = Field(ge=1)
    example: str | None = Field(max_length=1600)
    edit: Edit | None = None
    guided: bool
    kind: str | None = None
    goal: str | None = Field(default=None, max_length=500)
    tokens: int | None = None
    model: str | None = None
    cost_usd: float | None = None
    cached: bool = False
    sources: list[str] = Field(default_factory=list, max_length=4)

    @field_validator("example")
    @classmethod
    def limit_example_lines(cls, value: str | None) -> str | None:
        if value is not None and len(value.splitlines()) > 20:
            raise ValueError("Пример длиннее 20 строк")
        return value


class Limits(BaseModel):
    daily_tokens_left: int = Field(ge=0)
    daily_tokens: int = Field(ge=0)
    reason: str | None = None


def ask(payload):
    return send(payload, Answer)


def limits(user_id):
    return send({"user_id": user_id, "operation": "limits"}, Limits)


def send(payload, model):
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    if len(body) > 160000:
        raise InvariantViolationError("Для разбора выберите меньший фрагмент кода")
    stamp = str(int(time.time()))
    signature = hmac.new(
        settings.arena_tutor_secret.encode(), stamp.encode() + b"." + body, hashlib.sha256
    )
    url = settings.arena_tutor_url or settings.geekclass_host.rstrip("/") + "/api/arena/tutor"
    try:
        response = httpx.post(
            url,
            content=body,
            # A corrected answer can require a second generation and review.
            timeout=httpx.Timeout(115, connect=5),
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "X-Arena-Time": stamp,
                "X-Arena-Signature": signature.hexdigest(),
            },
        )
        if response.status_code == 409:
            raise HTTPException(409, "Дождись ответа на предыдущий вопрос.")
        if response.status_code == 429:
            raise HTTPException(
                429,
                "Не хватает доступного лимита Нейрослава. Проверь остаток в чате "
                "или обратись к преподавателю.",
            )
        if response.status_code == 502:
            try:
                error = response.json()
            except ValueError:
                error = None
            if isinstance(error, dict) and error.get("message") == "arena_tutor_incomplete":
                raise HTTPException(
                    502, "Ответ оборвался до проверки. Попробуй спросить об одной функции или условии."
                )
            raise HTTPException(502, "Сервис Нейрослава временно недоступен. Повтори вопрос позже.")
        response.raise_for_status()
        return model.model_validate_json(response.content).model_dump()
    except (httpx.HTTPError, ValidationError):
        raise ExternalServiceError(
            "GeekClass не смог ответить. Попробуйте позже или обратитесь к преподавателю."
        ) from None
