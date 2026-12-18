# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Examples compile, import without connecting, and register handlers."""

import importlib.util
import py_compile
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, cast

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def load_example(name: str) -> ModuleType:
    path = EXAMPLES / f"{name}.py"
    py_compile.compile(str(path), doraise=True)
    spec = importlib.util.spec_from_file_location(f"example_{name}", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_ping_bot_example() -> None:
    module = load_example("ping_bot")
    assert module.client is not None


def test_slash_bot_example_registers_command() -> None:
    module = load_example("slash_bot")
    assert {command.name for command in module.client.commands} == {"ping"}


def test_prefix_bot_example_registers_commands() -> None:
    module = load_example("prefix_bot")
    assert module.client.command_prefix == "!"


def test_autocomplete_bot_example_registers_commands() -> None:
    module = load_example("autocomplete_bot")
    assert {command.name for command in module.client.commands} == {"fruit", "Inspect user"}


def test_components_example_builds_payload() -> None:
    module = load_example("components")
    payload = cast("dict[str, Any]", module.build_payload())
    assert payload["embeds"][0]["title"] == "Status"
    assert len(payload["components"]) == 2


def test_docs_include_every_example() -> None:
    docs = (EXAMPLES.parent / "docs" / "examples.rst").read_text()
    for path in sorted(EXAMPLES.glob("*.py")):
        assert f"../examples/{path.name}" in docs, path.name
