# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Message components and modals, validated at construction.

Every documented Discord limit is checked when the object is built, so
an invalid payload fails at the call site instead of as an HTTP 400
after the interaction token has started expiring.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum

from discoherence.models import Json
from discoherence.snowflake import Snowflake


class ComponentType(IntEnum):
    ACTION_ROW = 1
    BUTTON = 2
    STRING_SELECT = 3
    TEXT_INPUT = 4
    USER_SELECT = 5
    ROLE_SELECT = 6
    MENTIONABLE_SELECT = 7
    CHANNEL_SELECT = 8


class ButtonStyle(IntEnum):
    PRIMARY = 1
    SECONDARY = 2
    SUCCESS = 3
    DANGER = 4
    LINK = 5
    PREMIUM = 6


class TextInputStyle(IntEnum):
    SHORT = 1
    PARAGRAPH = 2


def _check_length(name: str, value: str, minimum: int, maximum: int) -> None:
    if not minimum <= len(value) <= maximum:
        raise ValueError(f"{name} must be {minimum}-{maximum} characters, got {len(value)}")


@dataclass(frozen=True, slots=True)
class PartialEmoji:
    """An emoji reference: a unicode name, or a custom emoji by id."""

    name: str | None = None
    id: Snowflake | None = None
    animated: bool = False

    def __post_init__(self) -> None:
        if self.name is None and self.id is None:
            raise ValueError("emoji requires a name or an id")

    def to_json(self) -> Json:
        out: Json = {}
        if self.name is not None:
            out["name"] = self.name
        if self.id is not None:
            out["id"] = str(self.id)
        if self.animated:
            out["animated"] = True
        return out


type Emoji = str | PartialEmoji


def _emoji_json(emoji: Emoji) -> Json:
    return PartialEmoji(name=emoji).to_json() if isinstance(emoji, str) else emoji.to_json()


@dataclass(frozen=True, slots=True)
class Button:
    """A button. Link buttons carry ``url``; all others ``custom_id``."""

    style: ButtonStyle = ButtonStyle.PRIMARY
    label: str | None = None
    custom_id: str | None = None
    url: str | None = None
    disabled: bool = False
    emoji: Emoji | None = None
    sku_id: Snowflake | None = None

    def __post_init__(self) -> None:
        if self.label is not None:
            _check_length("button label", self.label, 1, 80)
        if self.custom_id is not None:
            _check_length("button custom_id", self.custom_id, 1, 100)
        if self.url is not None:
            _check_length("button url", self.url, 1, 512)
        if self.style is ButtonStyle.LINK:
            if self.url is None:
                raise ValueError("link button requires url")
            if self.custom_id is not None:
                raise ValueError("link button must not carry custom_id")
        elif self.style is ButtonStyle.PREMIUM:
            if self.sku_id is None:
                raise ValueError("premium button requires sku_id")
            if self.custom_id is not None or self.url is not None:
                raise ValueError("premium button must not carry custom_id or url")
        else:
            if self.custom_id is None:
                raise ValueError("button requires custom_id")
            if self.url is not None:
                raise ValueError("non-link button must not carry url")
        if self.label is None and self.emoji is None and self.style is not ButtonStyle.PREMIUM:
            raise ValueError("button requires a label or an emoji")

    def to_json(self) -> Json:
        out: Json = {"type": int(ComponentType.BUTTON), "style": int(self.style)}
        if self.label is not None:
            out["label"] = self.label
        if self.custom_id is not None:
            out["custom_id"] = self.custom_id
        if self.url is not None:
            out["url"] = self.url
        if self.sku_id is not None:
            out["sku_id"] = str(self.sku_id)
        if self.emoji is not None:
            out["emoji"] = _emoji_json(self.emoji)
        if self.disabled:
            out["disabled"] = True
        return out


@dataclass(frozen=True, slots=True)
class SelectOption:
    label: str
    value: str
    description: str | None = None
    emoji: Emoji | None = None
    default: bool = False

    def __post_init__(self) -> None:
        _check_length("select option label", self.label, 1, 100)
        _check_length("select option value", self.value, 1, 100)
        if self.description is not None:
            _check_length("select option description", self.description, 1, 100)

    def to_json(self) -> Json:
        out: Json = {"label": self.label, "value": self.value}
        if self.description is not None:
            out["description"] = self.description
        if self.emoji is not None:
            out["emoji"] = _emoji_json(self.emoji)
        if self.default:
            out["default"] = True
        return out


@dataclass(frozen=True, slots=True)
class StringSelect:
    """A string select menu. It occupies a whole action row."""

    custom_id: str
    options: tuple[SelectOption, ...]
    placeholder: str | None = None
    min_values: int = 1
    max_values: int = 1
    disabled: bool = False

    def __post_init__(self) -> None:
        _check_length("select custom_id", self.custom_id, 1, 100)
        if not 1 <= len(self.options) <= 25:
            raise ValueError(f"select requires 1-25 options, got {len(self.options)}")
        if self.placeholder is not None:
            _check_length("select placeholder", self.placeholder, 1, 150)
        if not 0 <= self.min_values <= 25:
            raise ValueError("select min_values must be 0-25")
        if not 1 <= self.max_values <= 25:
            raise ValueError("select max_values must be 1-25")
        if self.min_values > self.max_values:
            raise ValueError("select min_values must not exceed max_values")

    def to_json(self) -> Json:
        out: Json = {
            "type": int(ComponentType.STRING_SELECT),
            "custom_id": self.custom_id,
            "options": [option.to_json() for option in self.options],
            "min_values": self.min_values,
            "max_values": self.max_values,
        }
        if self.placeholder is not None:
            out["placeholder"] = self.placeholder
        if self.disabled:
            out["disabled"] = True
        return out


@dataclass(frozen=True, slots=True)
class TextInput:
    """A modal text field. It occupies a whole action row."""

    custom_id: str
    label: str
    style: TextInputStyle = TextInputStyle.SHORT
    min_length: int | None = None
    max_length: int | None = None
    required: bool = True
    value: str | None = None
    placeholder: str | None = None

    def __post_init__(self) -> None:
        _check_length("text input custom_id", self.custom_id, 1, 100)
        _check_length("text input label", self.label, 1, 45)
        if self.min_length is not None and not 0 <= self.min_length <= 4000:
            raise ValueError("text input min_length must be 0-4000")
        if self.max_length is not None and not 1 <= self.max_length <= 4000:
            raise ValueError("text input max_length must be 1-4000")
        if (
            self.min_length is not None
            and self.max_length is not None
            and self.min_length > self.max_length
        ):
            raise ValueError("text input min_length must not exceed max_length")
        if self.value is not None:
            _check_length("text input value", self.value, 0, 4000)
        if self.placeholder is not None:
            _check_length("text input placeholder", self.placeholder, 1, 100)

    def to_json(self) -> Json:
        out: Json = {
            "type": int(ComponentType.TEXT_INPUT),
            "custom_id": self.custom_id,
            "label": self.label,
            "style": int(self.style),
            "required": self.required,
        }
        if self.min_length is not None:
            out["min_length"] = self.min_length
        if self.max_length is not None:
            out["max_length"] = self.max_length
        if self.value is not None:
            out["value"] = self.value
        if self.placeholder is not None:
            out["placeholder"] = self.placeholder
        return out


type Component = Button | StringSelect | TextInput


@dataclass(frozen=True, slots=True)
class ActionRow:
    """One row: up to five buttons, or a single select or text input."""

    components: tuple[Component, ...]

    def __init__(self, *components: Component) -> None:
        if not components:
            raise ValueError("action row requires at least one component")
        if len(components) > 5:
            raise ValueError(f"action row holds at most 5 components, got {len(components)}")
        wide = [c for c in components if isinstance(c, (StringSelect, TextInput))]
        if wide and len(components) != 1:
            raise ValueError("a select or text input must occupy its action row alone")
        object.__setattr__(self, "components", components)

    def to_json(self) -> Json:
        return {
            "type": int(ComponentType.ACTION_ROW),
            "components": [component.to_json() for component in self.components],
        }


def validate_rows(rows: Sequence[ActionRow]) -> None:
    """A message or modal carries at most five action rows."""
    if len(rows) > 5:
        raise ValueError(f"at most 5 action rows, got {len(rows)}")


@dataclass(frozen=True, slots=True)
class Modal:
    """A modal dialog: 1-5 rows, each holding one text input.

    Bare ``TextInput`` items are wrapped in their own row.
    """

    custom_id: str
    title: str
    components: tuple[ActionRow, ...]

    def __init__(
        self,
        custom_id: str,
        title: str,
        components: Sequence[ActionRow | TextInput],
    ) -> None:
        _check_length("modal custom_id", custom_id, 1, 100)
        _check_length("modal title", title, 1, 45)
        rows = tuple(
            item if isinstance(item, ActionRow) else ActionRow(item) for item in components
        )
        if not 1 <= len(rows) <= 5:
            raise ValueError(f"modal requires 1-5 action rows, got {len(rows)}")
        for row in rows:
            if len(row.components) != 1 or not isinstance(row.components[0], TextInput):
                raise ValueError("modal rows must each hold exactly one text input")
        object.__setattr__(self, "custom_id", custom_id)
        object.__setattr__(self, "title", title)
        object.__setattr__(self, "components", rows)

    def to_json(self) -> Json:
        return {
            "custom_id": self.custom_id,
            "title": self.title,
            "components": [row.to_json() for row in self.components],
        }
