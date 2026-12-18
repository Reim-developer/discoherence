# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Component and modal validation and serialization tests."""

from __future__ import annotations

import pytest

from discoherence import (
    ActionRow,
    Button,
    ButtonStyle,
    Modal,
    PartialEmoji,
    SelectOption,
    Snowflake,
    StringSelect,
    TextInput,
    TextInputStyle,
)


def test_button_serialization() -> None:
    button = Button(
        style=ButtonStyle.SUCCESS, label="Go", custom_id="go", emoji="fire", disabled=True
    )
    assert button.to_json() == {
        "type": 2,
        "style": 3,
        "label": "Go",
        "custom_id": "go",
        "emoji": {"name": "fire"},
        "disabled": True,
    }
    link = Button(style=ButtonStyle.LINK, label="Docs", url="https://example.com")
    assert link.to_json()["url"] == "https://example.com"
    assert "custom_id" not in link.to_json()
    custom = Button(label="x", custom_id="x", emoji=PartialEmoji(id=Snowflake(9), animated=True))
    assert custom.to_json()["emoji"] == {"id": "9", "animated": True}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"label": "x" * 81, "custom_id": "a"},
        {"label": "x", "custom_id": "a" * 101},
        {"label": "x", "custom_id": ""},
        {"label": "x"},
        {"custom_id": "a"},
        {"label": "x", "custom_id": "a", "url": "https://example.com"},
        {"style": ButtonStyle.LINK, "label": "x"},
        {"style": ButtonStyle.LINK, "label": "x", "url": "https://e.com", "custom_id": "a"},
        {"style": ButtonStyle.PREMIUM, "label": "x"},
    ],
)
def test_button_validation(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="button"):
        Button(**kwargs)  # type: ignore[arg-type]


def test_string_select_serialization_and_validation() -> None:
    select = StringSelect(
        custom_id="pick",
        options=(SelectOption(label="One", value="1", default=True),),
        placeholder="Pick one",
        min_values=0,
    )
    payload = select.to_json()
    assert payload["type"] == 3
    assert payload["options"] == [{"label": "One", "value": "1", "default": True}]
    assert payload["min_values"] == 0
    with pytest.raises(ValueError, match="1-25 options"):
        StringSelect(custom_id="p", options=())
    with pytest.raises(ValueError, match="1-25 options"):
        StringSelect(
            custom_id="p",
            options=tuple(SelectOption(label=str(i), value=str(i)) for i in range(26)),
        )
    with pytest.raises(ValueError, match="min_values"):
        StringSelect(
            custom_id="p",
            options=(SelectOption(label="a", value="a"),),
            min_values=2,
            max_values=1,
        )
    with pytest.raises(ValueError, match="label"):
        SelectOption(label="x" * 101, value="v")
    with pytest.raises(ValueError, match="value"):
        SelectOption(label="x", value="v" * 101)


def test_action_row_rules() -> None:
    row = ActionRow(Button(label="a", custom_id="a"), Button(label="b", custom_id="b"))
    assert row.to_json()["type"] == 1
    assert len(row.to_json()["components"]) == 2
    with pytest.raises(ValueError, match="at least one"):
        ActionRow()
    with pytest.raises(ValueError, match="at most 5"):
        ActionRow(*[Button(label=str(i), custom_id=str(i)) for i in range(6)])
    select = StringSelect(custom_id="s", options=(SelectOption(label="a", value="a"),))
    with pytest.raises(ValueError, match="alone"):
        ActionRow(select, Button(label="a", custom_id="a"))
    with pytest.raises(ValueError, match="alone"):
        ActionRow(TextInput(custom_id="t", label="T"), Button(label="a", custom_id="a"))


def test_text_input_and_modal() -> None:
    modal = Modal(
        custom_id="feedback",
        title="Feedback",
        components=[
            TextInput(custom_id="name", label="Name", max_length=50),
            ActionRow(
                TextInput(
                    custom_id="body",
                    label="Body",
                    style=TextInputStyle.PARAGRAPH,
                    required=False,
                    placeholder="Say it",
                )
            ),
        ],
    )
    payload = modal.to_json()
    assert payload["custom_id"] == "feedback"
    assert payload["components"][0]["components"][0]["label"] == "Name"
    assert payload["components"][1]["components"][0]["style"] == 2
    with pytest.raises(ValueError, match="title"):
        Modal(custom_id="m", title="x" * 46, components=[TextInput(custom_id="t", label="T")])
    with pytest.raises(ValueError, match="label"):
        TextInput(custom_id="t", label="x" * 46)
    with pytest.raises(ValueError, match="1-5"):
        Modal(custom_id="m", title="M", components=[])
    with pytest.raises(ValueError, match="text input"):
        Modal(custom_id="m", title="M", components=[ActionRow(Button(label="a", custom_id="a"))])
    with pytest.raises(ValueError, match="min_length"):
        TextInput(custom_id="t", label="T", min_length=10, max_length=5)
    with pytest.raises(ValueError, match="custom_id"):
        Modal(custom_id="x" * 101, title="M", components=[TextInput(custom_id="t", label="T")])
