"""Starter code shared by package validation and the editor API."""
from __future__ import annotations

from pathlib import Path

from shared.kernel import InvariantViolationError


def build_slot_template_code(
    *,
    slot_key: str,
    code_api_mode: str,
    package_root: Path | None = None,
) -> str:
    if package_root is not None:
        template = package_root / "templates" / f"{slot_key}.py"
        if package_root.resolve() not in template.resolve().parents:
            raise InvariantViolationError("Путь шаблона выходит за пределы пакета")
        if template.is_file():
            return template.read_text(encoding="utf-8")
    # Catalog-only games may use the default one-argument protocol.
    function = "make_move" if code_api_mode == "script_based" else "make_choice"
    return (
        f"def {function}(state):\n"
        "    # Добавьте вашу стратегию принятия решения\n"
        '    return "stay"\n'
    )
