"""Guard admission uses LAN proofs; monitoring never trusts browser heartbeats."""
from __future__ import annotations

from datetime import datetime, timedelta
from contextvars import ContextVar
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import jwt

from identity.domain.model import AppSession, AuthProvider
from shared.config.settings import settings
from shared.kernel import ForbiddenError, InvariantViolationError, ExternalServiceError, utc_now
from training_lobby.domain.model import Lobby, LobbyStatus

request_admissions: ContextVar[dict] = ContextVar("arena_guard_admissions", default={})


class GuardUnavailable(ExternalServiceError):
    code = "guard_unavailable"


class GuardAuthorizationRequired(ForbiddenError):
    code = "guard_authorization_required"


def call_guard(path: str, actor_id: int, **payload) -> dict:
    if path not in {"rooms", "snapshot", "proofs/start", "proofs/consume"}:
        raise ValueError("Unsupported Guard operation")
    origin = settings.guard_url
    parsed = urlsplit(origin)
    if (not settings.guard_service_secret or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
            or (parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}))):
        raise GuardUnavailable("Guard не настроен. Обратитесь к преподавателю.")
    at = int(utc_now().timestamp())
    token = jwt.encode({"sub": "gamearena", "aud": "guard:arena", "iat": at, "exp": at + 30},
                       settings.guard_service_secret, algorithm="HS256")
    try:
        with httpx.Client(timeout=httpx.Timeout(5, connect=3), follow_redirects=False) as client:
            response = client.post(origin.rstrip("/") + "/api/v1/internal/arena/network/" + path,
                                   json={"actor_id": actor_id, **payload},
                                   headers={"Authorization": "Bearer " + token})
        if len(response.content) > 2 * 1024 * 1024:
            raise ValueError()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError()
        if response.status_code in {401, 403, 404, 409}:
            raise GuardAuthorizationRequired("Подключитесь к сети exam выбранного кабинета и авторизуйте устройство в Guard.")
        if response.status_code != 200:
            raise ValueError()
        return data
    except (httpx.HTTPError, ValueError):
        raise GuardUnavailable("Не удалось проверить учебную сеть через Guard. Повторите попытку.") from None


def external_id(session: AppSession) -> int:
    if session.provider is not AuthProvider.GEEKCLASS:
        raise GuardAuthorizationRequired("Для честного режима войдите через GeekClass.")
    try:
        value = int(session.external_user_id)
        if value <= 0:
            raise ValueError()
        return value
    except (TypeError, ValueError):
        raise GuardAuthorizationRequired("В сессии GeekClass отсутствует идентификатор пользователя.") from None


def parse_time(value: str) -> datetime:
    at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if at.tzinfo is None:
        raise ValueError("Missing timezone")
    return at


def team_has_network(lobby: Lobby, user_id: str) -> bool:
    if not lobby.fair_mode or user_id.startswith("bot:"):
        return True
    binding = lobby.guard_bindings.get(user_id, {})
    if binding.get("staff"):
        return True
    try:
        return binding.get("state") == "online" and 0 <= (utc_now() - parse_time(binding["checked_at"])).total_seconds() <= 20
    except (KeyError, ValueError, TypeError):
        return False


class LobbyGuardService:
    def __init__(self, lobbies) -> None:
        self.lobbies = lobbies

    def rooms(self, session: AppSession) -> dict:
        return call_guard("rooms", external_id(session))

    def configure(self, lobby_id: str, session: AppSession, enabled: bool, room_id: str | None) -> Lobby:
        room = None
        if enabled:
            rooms = self.rooms(session).get("items", [])
            room = next((item for item in rooms if item.get("id") == room_id), None)
            if not room:
                raise GuardAuthorizationRequired("Выберите доступный вам кабинет Guard.")
        with self.lobbies._lobby_mutation(lobby_id):
            lobby = self.lobbies.get_lobby(lobby_id)
            # Keep every student's admission conditions fixed throughout participation.
            if lobby.teams:
                raise InvariantViolationError("Менять честный режим можно только в пустом лобби.")
            if lobby.status not in {LobbyStatus.DRAFT, LobbyStatus.OPEN, LobbyStatus.STOPPED}:
                raise InvariantViolationError("Сначала остановите лобби.")
            if enabled and not lobby.fair_mode:
                lobby.tutor_mode = None
            lobby.fair_mode = enabled
            lobby.guard_room_id = room_id if enabled else None
            lobby.guard_room_name = room["name"] if room else None
            lobby.guard_actor_id = external_id(session) if enabled else None
            lobby.guard_version += 1
            lobby.guard_bindings = {}
            self.lobbies._repository.save(lobby)
            return lobby

    @staticmethod
    def context(lobby: Lobby, session: AppSession, operation: str) -> list:
        return [lobby.lobby_id, lobby.guard_version, lobby.guard_room_id, lobby.guard_actor_id,
                session.session_id, external_id(session), operation]

    def authorize(self, lobby_id: str, session: AppSession, operation: str, ticket: str | None,
                  proof_ids: list[str], *, cacheable: bool = False) -> dict | None:
        lobby = self.lobbies.get_lobby(lobby_id)
        if not lobby.fair_mode:
            return None
        original = self.context(lobby, session, operation)
        if lobby.status in {LobbyStatus.STOPPED, LobbyStatus.CLOSED}:
            raise GuardAuthorizationRequired("Лобби остановлено. Вход и участие недоступны.")
        binding = lobby.guard_bindings.get(lobby.actor(session), {})
        if cacheable and binding.get("app_session_id") == session.session_id and team_has_network(lobby, lobby.actor(session)):
            try:
                if utc_now() < parse_time(binding["proof_until"]):
                    return None
            except (KeyError, ValueError, TypeError):
                pass
        payload = dict(room_id=lobby.guard_room_id, user_id=external_id(session), lobby_id=lobby_id)
        if not ticket:
            client_id = str(uuid4())
            result = call_guard("proofs/start", lobby.guard_actor_id, client_id=client_id, **payload,
                                **({"router_id": binding["router_id"]} if binding.get("router_id") else {}))
            items = result.get("items")
            if result.get("state") != "ready" or not isinstance(items, list) or not 1 <= len(items) <= 4:
                raise GuardUnavailable("Guard не может подтвердить учебную сеть. Проверьте подключение и авторизацию устройства.")
            if not all(isinstance(item, dict) and all(isinstance(item.get(key), str) and item[key] for key in ("id", "token", "url")) for item in items):
                raise GuardUnavailable("Guard вернул некорректное подтверждение сети.")
            token = jwt.encode({"sub": "arena-lan-proof", "aud": "arena:operation", "context": original,
                                "client_id": client_id, "ids": [item["id"] for item in items],
                                "exp": utc_now() + timedelta(seconds=45)}, settings.jwt_secret, algorithm="HS256")
            return {"code": "guard_proof_required", "ticket": token, "items": items,
                    "message": "Подключитесь к сети exam и авторизуйте устройство в Guard."}
        try:
            claims = jwt.decode(ticket, settings.jwt_secret, algorithms=["HS256"], audience="arena:operation")
            if claims["sub"] != "arena-lan-proof" or claims["context"] != original:
                raise ValueError()
            ids = [value for value in proof_ids if value in claims["ids"]]
            if not ids:
                raise ValueError()
        except (jwt.PyJWTError, ValueError, KeyError, TypeError):
            raise GuardAuthorizationRequired("Подтверждение сети истекло или относится к другому действию. Повторите вход.") from None
        result = None
        for proof_id in ids:
            try:
                result = call_guard("proofs/consume", lobby.guard_actor_id, client_id=claims["client_id"],
                                    proof_id=proof_id, **payload)
                break
            except ForbiddenError:
                continue
        if not result or result.get("authorized") is not True or result.get("user_id") != external_id(session):
            raise GuardAuthorizationRequired("Подключитесь к сети exam и авторизуйте это устройство в Guard.")
        try:
            if not all(isinstance(result.get(key), str) and result[key] for key in ("device_id", "router_id", "session_id")):
                raise ValueError()
            proved_at = parse_time(result["proved_at"])
            observed_at = parse_time(result["last_confirmed_at"])
            if not 0 <= (utc_now() - proved_at).total_seconds() <= 45 or not 0 <= (utc_now() - observed_at).total_seconds() <= 20:
                raise ValueError()
        except (KeyError, ValueError, TypeError):
            raise GuardUnavailable("Guard вернул устаревшее подтверждение сети.") from None
        if binding.get("session_id") and binding["session_id"] != result["session_id"]:
            # Preserve a short disconnect/reconnect even if the student proves
            # the new network session before the next background poll.
            self.poll(lobby_id)
        with self.lobbies._lobby_mutation(lobby_id):
            lobby = self.lobbies.get_lobby(lobby_id)
            if not lobby.fair_mode or self.context(lobby, session, operation) != original or lobby.status in {LobbyStatus.STOPPED, LobbyStatus.CLOSED}:
                raise GuardAuthorizationRequired("Условия лобби изменились. Повторите вход.")
            previous = lobby.guard_bindings.get(lobby.actor(session), {})
            if previous.get("device_id") and previous["device_id"] != result["device_id"]:
                raise GuardAuthorizationRequired("Вернитесь на исходное устройство в учебной сети.")
            lobby.guard_bindings[lobby.actor(session)] = {
                "user_id": external_id(session), "app_session_id": session.session_id,
                "session_id": result["session_id"], "device_id": result["device_id"], "router_id": result["router_id"],
                "state": "online", "checked_at": utc_now().isoformat(),
                "bound_at": previous.get("bound_at", proved_at.isoformat()),
                "proof_until": min(proved_at + timedelta(seconds=10), observed_at + timedelta(seconds=20)).isoformat(),
            }
            self.lobbies._repository.save(lobby)
        return None

    def poll_all(self) -> None:
        for lobby in self.lobbies.list_lobbies():
            if lobby.fair_mode and lobby.guard_bindings and lobby.status not in {LobbyStatus.STOPPED, LobbyStatus.CLOSED}:
                try:
                    self.poll(lobby.lobby_id)
                except Exception:
                    import logging
                    logging.getLogger(__name__).exception("Guard monitor failed for %s", lobby.lobby_id)

    def poll(self, lobby_id: str) -> None:
        lobby = self.lobbies.get_lobby(lobby_id)
        version = lobby.guard_version
        room_id, actor_id = lobby.guard_room_id, lobby.guard_actor_id
        bindings = {name: dict(value) for name, value in lobby.guard_bindings.items()
                    if not value.get("staff") and self.lobbies.find_user_team_in_lobby(lobby_id, name)}
        if not bindings:
            return
        try:
            sessions = list({value["session_id"] for value in bindings.values()})
            snapshots = []
            for offset in range(0, len(sessions), 200):
                snapshot = call_guard("snapshot", actor_id, room_id=room_id,
                                      session_ids=sessions[offset:offset + 200],
                                      since=min(value.get("monitor_since", value["bound_at"]) for value in bindings.values()))
                self._validate_snapshot(snapshot, room_id, bindings)
                snapshots.append(snapshot)
            data = {**snapshots[0], "items": [item for snapshot in snapshots for item in snapshot["items"]],
                    "events": list({event["id"]: event for snapshot in snapshots for event in snapshot["events"]}.values()),
                    "history_complete": all(snapshot.get("history_complete") is True for snapshot in snapshots)}
        except (ExternalServiceError, ForbiddenError, ValueError, KeyError, TypeError):
            data = None
        with self.lobbies._lobby_mutation(lobby_id):
            current = self.lobbies.get_lobby(lobby_id)
            if current.guard_version != version or not current.fair_mode or current.status in {LobbyStatus.STOPPED, LobbyStatus.CLOSED}:
                return
            for name, binding in bindings.items():
                if current.guard_bindings.get(name) != binding or not self.lobbies.find_user_team_in_lobby(lobby_id, name):
                    continue
                item = next((item for item in data["items"] if item["session_id"] == binding["session_id"]), {}) if data else {}
                binding["state"] = item.get("state", "unknown")
                binding["checked_at"] = utc_now().isoformat()
                if data and data.get("history_complete") is True:
                    binding["monitor_since"] = max(parse_time(binding["bound_at"]), parse_time(data["server_time"]) - timedelta(seconds=20)).isoformat()
                current.guard_bindings[name] = binding
                if data:
                    routers = {router["id"]: router for router in data["room"].get("routers", [])}
                    for event in data["events"]:
                        if (event.get("session_id") == binding["session_id"] and event["kind"] == "device_disconnected"
                                and event.get("router_id") == binding["router_id"]
                                and parse_time(event["occurred_at"]) >= parse_time(binding["bound_at"])
                                and routers.get(binding["router_id"], {}).get("fresh") is True):
                            key = str(event["id"]) + ":" + name
                            if not any(row["id"] == key for row in current.guard_events):
                                current.guard_events.append({"id": key, "user_id": name, "kind": "device_disconnected",
                                                             "occurred_at": event["occurred_at"], "acknowledged": False})
                if not team_has_network(current, name):
                    team_id = self.lobbies.find_user_team_in_lobby(lobby_id, name)
                    if team_id and team_id in current.teams:
                        current.mark_ready(team_id, False, "Требуется подтверждение учебной сети")
            self.lobbies._repository.save(current)

    @staticmethod
    def _validate_snapshot(data: dict, room_id: str, bindings: dict) -> None:
        if data["room"]["id"] != room_id or abs((utc_now() - parse_time(data["server_time"])).total_seconds()) > 20:
            raise ValueError("Invalid snapshot room or age")
        if not isinstance(data["items"], list) or not isinstance(data["events"], list):
            raise ValueError("Invalid snapshot")
        expected = {value["session_id"]: value for value in bindings.values()}
        for item in data["items"]:
            bound = expected.get(item["session_id"])
            if not bound or item["state"] not in {"online", "offline", "unknown", "unbound"}:
                raise ValueError("Invalid session")
            if item.get("user_id") != bound["user_id"] or item.get("device_id") != bound["device_id"] or item.get("router_id") != bound["router_id"]:
                raise ValueError("Session identity changed")
        for event in data["events"]:
            if not isinstance(event.get("id"), str) or not isinstance(event.get("kind"), str):
                raise ValueError("Invalid network event")
            if parse_time(event["occurred_at"]) > utc_now() + timedelta(seconds=5):
                raise ValueError("Invalid event time")

    def presence(self, lobby_id: str) -> dict:
        lobby = self.lobbies.get_lobby(lobby_id)
        return {"participants": [{"user_id": name, "state": value.get("state", "unknown") if team_has_network(lobby, name) else "unknown" if value.get("state") == "online" else value.get("state", "unknown"),
                                  "checked_at": value.get("checked_at")}
                                 for name, value in lobby.guard_bindings.items()
                                 if not value.get("staff") and self.lobbies.find_user_team_in_lobby(lobby_id, name)],
                "events": list(lobby.guard_events)}

    def acknowledge(self, lobby_id: str, event_id: str) -> None:
        with self.lobbies._lobby_mutation(lobby_id):
            lobby = self.lobbies.get_lobby(lobby_id)
            for event in lobby.guard_events:
                if event["id"] == event_id:
                    event["acknowledged"] = True
            self.lobbies._repository.save(lobby)
