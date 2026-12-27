import hashlib
import hmac
import json
import time

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator

from shared.config.settings import settings
from shared.kernel import ExternalServiceError, InvariantViolationError


class Answer(BaseModel):
    answer: str = Field(min_length=1, max_length=2600)
    line: int | None = Field(ge=1)
    example: str | None = Field(max_length=1600)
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
        if response.status_code in {409, 429}:
            message = (
                "Дождитесь ответа на предыдущий вопрос"
                if response.status_code == 409
                else "Достигнут лимит помощника в GeekClass"
            )
            raise HTTPException(response.status_code, message)
        response.raise_for_status()
        return model.model_validate_json(response.content).model_dump()
    except (httpx.HTTPError, ValidationError):
        raise ExternalServiceError(
            "GeekClass не смог ответить. Попробуйте позже или обратитесь к преподавателю."
        ) from None
