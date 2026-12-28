"""Starter code shared by package validation and the editor API."""
from __future__ import annotations

from pathlib import Path


def build_slot_template_code(
    *,
    slot_key: str,
    code_api_mode: str,
    game_slug: str | None = None,
    package_root: Path | None = None,
) -> str:
    if package_root is not None:
        template_path = package_root / "templates" / f"{slot_key}.py"
        if template_path.is_file():
            return template_path.read_text(encoding="utf-8")
    if game_slug == "maze_escape_v1" and slot_key == "agent":
        return (
            "def make_move(x, y, maze):\n"
            f"    \"\"\"Starter template for slot '{slot_key}'.\"\"\"\n"
            "    # Проверьте соседние клетки и верните up/down/left/right\n"
            "    return \"right\"\n"
        )
    if game_slug == "coins_right_down_v1" and slot_key == "agent":
        return (
            "def make_move(x, y, board):\n"
            f"    \"\"\"Starter template for slot '{slot_key}'.\"\"\"\n"
            "    # Верните right или down\n"
            "    return \"right\"\n"
        )
    if game_slug == "ttt_connect5_v1" and slot_key == "bot":
        return (
            "def make_choice(field, role):\n"
            "    # field[x][y]: 0 — свободно, 1 — крестик, -1 — нолик.\n"
            "    # role — ваш знак (1 или -1), знак соперника — -role.\n"
            "    # Верните координаты свободной клетки: x, y\n"
            "    return 0, 0\n"
        )
    if game_slug == "tanks_ctf_v1" and slot_key == "driver":
        return (
            "def make_choice(x, y, map_state):\n"
            f"    \"\"\"Starter template for slot '{slot_key}'.\"\"\"\n"
            "    # Верните go_up/go_down/go_left/go_right или fire_up/fire_down/fire_left/fire_right\n"
            "    return \"go_right\"\n"
        )
    function_name = _resolve_template_function_name(slot_key=slot_key, code_api_mode=code_api_mode)
    if function_name == "place_tower":
        default_return = "0"
    elif function_name == "make_support":
        default_return = '"none"'
    else:
        default_return = '"stay"'
    return (
        f"def {function_name}(state):\n"
        f"    \"\"\"Starter template for slot '{slot_key}'.\"\"\"\n"
        "    # Добавьте вашу стратегию принятия решения\n"
        f"    return {default_return}\n"
    )


def _resolve_template_function_name(*, slot_key: str, code_api_mode: str) -> str:
    normalized = slot_key.strip().lower()
    if normalized == "defender":
        return "place_tower"
    if normalized == "support":
        return "make_support"
    if code_api_mode == "script_based":
        return "make_move"
    return "make_choice"
