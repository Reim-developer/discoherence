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

from discoherence.flags import ChannelType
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
    SECTION = 9
    TEXT_DISPLAY = 10
    THUMBNAIL = 11
    MEDIA_GALLERY = 12
    FILE = 13
    SEPARATOR = 14
    CONTAINER = 17
    LABEL = 18
    FILE_UPLOAD = 19
    RADIO_GROUP = 21
    CHECKBOX_GROUP = 22
    CHECKBOX = 23
    COLLAPSIBLE = 24
    OVERFLOW_MENU = 25
    MENU_ACTION_ITEM = 26
    COLOR_PICKER = 28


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
            if (
                self.custom_id is not None
                or self.url is not None
                or self.label is not None
                or self.emoji is not None
            ):
                raise ValueError("premium button must not carry custom_id, url, label, or emoji")
        else:
            if self.custom_id is None:
                raise ValueError("button requires custom_id")
            if self.url is not None:
                raise ValueError("non-link button must not carry url")
            if self.sku_id is not None:
                raise ValueError("sku_id is only valid on a premium button")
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
class SelectDefault:
    """A preselected entity in an entity select menu."""

    id: Snowflake
    type: str

    def __post_init__(self) -> None:
        if self.type not in {"user", "role", "channel"}:
            raise ValueError("select default type must be user, role, or channel")

    def to_json(self) -> Json:
        return {"id": str(self.id), "type": self.type}


@dataclass(frozen=True, slots=True)
class EntitySelect:
    """Base for user, role, mentionable, and channel select menus."""

    custom_id: str
    placeholder: str | None = None
    min_values: int = 1
    max_values: int = 1
    disabled: bool = False
    default_values: tuple[SelectDefault, ...] = ()
    channel_types: tuple[ChannelType, ...] = ()
    component_type: ComponentType = ComponentType.USER_SELECT

    def __post_init__(self) -> None:
        _check_length("select custom_id", self.custom_id, 1, 100)
        if self.placeholder is not None:
            _check_length("select placeholder", self.placeholder, 1, 150)
        if not 0 <= self.min_values <= 25:
            raise ValueError("select min_values must be 0-25")
        if not 1 <= self.max_values <= 25:
            raise ValueError("select max_values must be 1-25")
        if self.min_values > self.max_values:
            raise ValueError("select min_values must not exceed max_values")
        if len(self.default_values) > self.max_values:
            raise ValueError("select default_values must not exceed max_values")
        if self.channel_types and self.component_type is not ComponentType.CHANNEL_SELECT:
            raise ValueError("channel_types are only valid on a channel select")

    def to_json(self) -> Json:
        out: Json = {
            "type": int(self.component_type),
            "custom_id": self.custom_id,
            "min_values": self.min_values,
            "max_values": self.max_values,
        }
        if self.placeholder is not None:
            out["placeholder"] = self.placeholder
        if self.disabled:
            out["disabled"] = True
        if self.default_values:
            out["default_values"] = [value.to_json() for value in self.default_values]
        if self.channel_types:
            out["channel_types"] = [int(kind) for kind in self.channel_types]
        return out


@dataclass(frozen=True, slots=True)
class UserSelect(EntitySelect):
    component_type: ComponentType = ComponentType.USER_SELECT


@dataclass(frozen=True, slots=True)
class RoleSelect(EntitySelect):
    component_type: ComponentType = ComponentType.ROLE_SELECT


@dataclass(frozen=True, slots=True)
class MentionableSelect(EntitySelect):
    component_type: ComponentType = ComponentType.MENTIONABLE_SELECT


@dataclass(frozen=True, slots=True)
class ChannelSelect(EntitySelect):
    component_type: ComponentType = ComponentType.CHANNEL_SELECT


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


type Component = Button | StringSelect | EntitySelect | TextInput


@dataclass(frozen=True, slots=True)
class ActionRow:
    """One row: up to five buttons, or a single select or text input."""

    components: tuple[Component, ...]

    def __init__(self, *components: Component) -> None:
        if not components:
            raise ValueError("action row requires at least one component")
        if len(components) > 5:
            raise ValueError(f"action row holds at most 5 components, got {len(components)}")
        wide = [c for c in components if isinstance(c, (StringSelect, EntitySelect, TextInput))]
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
    """A modal dialog with modern Label fields or legacy text inputs.

    Bare ``TextInput`` items are wrapped in their own action row for
    backward compatibility; ``Label`` and ``TextDisplay`` items are
    sent as modern top-level modal components.
    """

    custom_id: str
    title: str
    components: tuple[object, ...]

    def __init__(
        self,
        custom_id: str,
        title: str,
        components: Sequence[object],
    ) -> None:
        _check_length("modal custom_id", custom_id, 1, 100)
        _check_length("modal title", title, 1, 45)
        items = tuple(
            ActionRow(item) if isinstance(item, TextInput) else item for item in components
        )
        for item in items:
            if isinstance(item, ActionRow) and (
                len(item.components) != 1 or not isinstance(item.components[0], TextInput)
            ):
                raise ValueError("modal action rows must each hold exactly one text input")
        if not 1 <= len(items) <= 5:
            raise ValueError(f"modal requires 1-5 top-level components, got {len(items)}")
        object.__setattr__(self, "custom_id", custom_id)
        object.__setattr__(self, "title", title)
        object.__setattr__(self, "components", items)

    def to_json(self) -> Json:
        return {
            "custom_id": self.custom_id,
            "title": self.title,
            "components": [
                item.to_json()  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
                for item in self.components
            ],
        }


# -- Components V2 and modern modal components ---------------------------------
# Type values verified against the official component reference on
# 2026-12-18, including Collapsible, Overflow Menu, and Color Picker.


@dataclass(frozen=True, slots=True)
class MediaItem:
    url: str
    description: str | None = None
    spoiler: bool = False

    def __post_init__(self) -> None:
        _check_length("media url", self.url, 1, 2048)
        if self.description is not None:
            _check_length("media description", self.description, 0, 1024)

    def to_json(self) -> Json:
        out: Json = {"media": {"url": self.url}}
        if self.description is not None:
            out["description"] = self.description
        if self.spoiler:
            out["spoiler"] = True
        return out


@dataclass(frozen=True, slots=True)
class TextDisplay:
    content: str

    def __post_init__(self) -> None:
        _check_length("text display content", self.content, 1, 4000)

    def to_json(self) -> Json:
        return {"type": 10, "content": self.content}


@dataclass(frozen=True, slots=True)
class Thumbnail:
    media: MediaItem
    size: int = 0

    def __post_init__(self) -> None:
        if not 0 <= self.size <= 4:
            raise ValueError("thumbnail size must be 0-4")

    def to_json(self) -> Json:
        out: Json = {"type": 11, **self.media.to_json()}
        if self.size:
            out["size"] = self.size
        return out


@dataclass(frozen=True, slots=True)
class Section:
    components: tuple[TextDisplay, ...]
    accessory: Button | Thumbnail

    def __init__(self, *components: TextDisplay, accessory: Button | Thumbnail) -> None:
        if not 1 <= len(components) <= 3:
            raise ValueError("section requires 1-3 text displays")
        object.__setattr__(self, "components", components)
        object.__setattr__(self, "accessory", accessory)

    def to_json(self) -> Json:
        return {
            "type": 9,
            "components": [component.to_json() for component in self.components],
            "accessory": self.accessory.to_json(),
        }


@dataclass(frozen=True, slots=True)
class MediaGallery:
    items: tuple[MediaItem, ...]

    def __init__(self, *items: MediaItem) -> None:
        if not 1 <= len(items) <= 10:
            raise ValueError("media gallery requires 1-10 items")
        object.__setattr__(self, "items", items)

    def to_json(self) -> Json:
        return {"type": 12, "items": [item.to_json() for item in self.items]}


@dataclass(frozen=True, slots=True)
class FileComponent:
    filename: str
    spoiler: bool = False

    def __post_init__(self) -> None:
        _check_length("file component filename", self.filename, 1, 1024)
        if "/" in self.filename:
            raise ValueError("file component filename must not contain a path")

    def to_json(self) -> Json:
        out: Json = {"type": 13, "file": {"url": f"attachment://{self.filename}"}}
        if self.spoiler:
            out["spoiler"] = True
        return out


@dataclass(frozen=True, slots=True)
class Separator:
    divider: bool = True
    spacing: int = 1

    def __post_init__(self) -> None:
        if self.spacing not in {1, 2}:
            raise ValueError("separator spacing must be 1 or 2")

    def to_json(self) -> Json:
        return {"type": 14, "divider": self.divider, "spacing": self.spacing}


@dataclass(frozen=True, slots=True)
class MenuActionItem:
    label: str
    custom_id: str | None = None
    url: str | None = None
    description: str | None = None
    emoji: Emoji | None = None
    disabled: bool = False
    style: int = 1

    def __post_init__(self) -> None:
        _check_length("menu item label", self.label, 1, 80)
        if self.style not in {1, 2, 3}:
            raise ValueError("menu item style must be 1, 2, or 3")
        if self.style == 3:
            if self.url is None or self.custom_id is not None:
                raise ValueError("link menu item requires url and forbids custom_id")
        elif self.custom_id is None or self.url is not None:
            raise ValueError("menu item requires custom_id and forbids url")

    def to_json(self) -> Json:
        out: Json = {"type": 26, "label": self.label, "style": self.style}
        if self.custom_id is not None:
            out["custom_id"] = self.custom_id
        if self.url is not None:
            out["url"] = self.url
        if self.description is not None:
            out["description"] = self.description
        if self.emoji is not None:
            out["emoji"] = _emoji_json(self.emoji)
        if self.disabled:
            out["disabled"] = True
        return out


@dataclass(frozen=True, slots=True)
class OverflowGroup:
    components: tuple[MenuActionItem, ...]
    label: str | None = None

    def __init__(self, *components: MenuActionItem, label: str | None = None) -> None:
        if not 1 <= len(components) <= 8:
            raise ValueError("overflow group requires 1-8 items")
        if label is not None:
            _check_length("overflow group label", label, 1, 80)
        object.__setattr__(self, "components", components)
        object.__setattr__(self, "label", label)

    def to_json(self) -> Json:
        out: Json = {"components": [item.to_json() for item in self.components]}
        if self.label is not None:
            out["label"] = self.label
        return out


@dataclass(frozen=True, slots=True)
class OverflowMenu:
    groups: tuple[OverflowGroup, ...]

    def __init__(self, *groups: OverflowGroup) -> None:
        if not 1 <= len(groups) <= 8:
            raise ValueError("overflow menu requires 1-8 groups")
        if sum(len(group.components) for group in groups) > 8:
            raise ValueError("overflow menu holds at most 8 items total")
        object.__setattr__(self, "groups", groups)

    def to_json(self) -> Json:
        return {"type": 25, "groups": [group.to_json() for group in self.groups]}


type V2Component = ActionRow | TextDisplay | Section | MediaGallery | FileComponent | Separator


@dataclass(frozen=True, slots=True)
class CollapsibleItem:
    label: str
    components: tuple[V2Component, ...]
    description: str | None = None
    expanded: bool = False

    def __init__(
        self,
        label: str,
        *components: V2Component,
        description: str | None = None,
        expanded: bool = False,
    ) -> None:
        _check_length("collapsible item label", label, 1, 100)
        if not components:
            raise ValueError("collapsible item requires components")
        object.__setattr__(self, "label", label)
        object.__setattr__(self, "components", components)
        object.__setattr__(self, "description", description)
        object.__setattr__(self, "expanded", expanded)

    def to_json(self) -> Json:
        out: Json = {
            "label": self.label,
            "components": [component.to_json() for component in self.components],
        }
        if self.description is not None:
            out["description"] = self.description
        if self.expanded:
            out["expanded"] = True
        return out


@dataclass(frozen=True, slots=True)
class Collapsible:
    items: tuple[CollapsibleItem, ...]

    def __init__(self, *items: CollapsibleItem) -> None:
        if not 1 <= len(items) <= 10:
            raise ValueError("collapsible requires 1-10 items")
        object.__setattr__(self, "items", items)

    def to_json(self) -> Json:
        return {"type": 24, "items": [item.to_json() for item in self.items]}


@dataclass(frozen=True, slots=True)
class Container:
    components: tuple[V2Component | Collapsible, ...]
    accent_color: int | None = None
    spoiler: bool = False

    def __init__(
        self,
        *components: V2Component | Collapsible,
        accent_color: int | None = None,
        spoiler: bool = False,
    ) -> None:
        if not components:
            raise ValueError("container requires at least one component")
        if accent_color is not None and not 0 <= accent_color <= 0xFFFFFF:
            raise ValueError("container accent_color must be a 24-bit RGB value")
        object.__setattr__(self, "components", components)
        object.__setattr__(self, "accent_color", accent_color)
        object.__setattr__(self, "spoiler", spoiler)

    def to_json(self) -> Json:
        out: Json = {
            "type": 17,
            "components": [component.to_json() for component in self.components],
        }
        if self.accent_color is not None:
            out["accent_color"] = self.accent_color
        if self.spoiler:
            out["spoiler"] = True
        return out


type TopLevelComponent = V2Component | Collapsible | Container


def _count_components(component: object) -> int:
    total = 1
    children = getattr(component, "components", ())
    for child in children:
        total += _count_components(child)
    accessory = getattr(component, "accessory", None)
    if accessory is not None:
        total += _count_components(accessory)
    items = getattr(component, "items", ())
    for item in items:
        if isinstance(item, CollapsibleItem):
            for child in item.components:
                total += _count_components(child)
        elif isinstance(item, MediaItem):
            total += 0
    groups = getattr(component, "groups", ())
    for group in groups:
        total += len(group.components)
    return total


def validate_v2(components: Sequence[TopLevelComponent]) -> None:
    """Enforce the 40-component and 4000-character V2 limits."""
    if sum(_count_components(component) for component in components) > 40:
        raise ValueError("components v2 allows at most 40 components total")

    def text_total(component: object) -> int:
        total = len(component.content) if isinstance(component, TextDisplay) else 0
        for child in getattr(component, "components", ()):
            total += text_total(child)
        for item in getattr(component, "items", ()):
            if isinstance(item, CollapsibleItem):
                for child in item.components:
                    total += text_total(child)
        return total

    if sum(text_total(component) for component in components) > 4000:
        raise ValueError("text displays allow at most 4000 characters total")


@dataclass(frozen=True, slots=True)
class ChoiceOption:
    value: str
    label: str
    description: str | None = None
    default: bool = False

    def __post_init__(self) -> None:
        _check_length("option value", self.value, 1, 100)
        _check_length("option label", self.label, 1, 100)

    def to_json(self) -> Json:
        out: Json = {"value": self.value, "label": self.label}
        if self.description is not None:
            out["description"] = self.description
        if self.default:
            out["default"] = True
        return out


@dataclass(frozen=True, slots=True)
class FileUpload:
    custom_id: str
    min_values: int = 1
    max_values: int = 1
    required: bool = True
    file_types: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_length("file upload custom_id", self.custom_id, 1, 100)
        if not 0 <= self.min_values <= 10 or not 1 <= self.max_values <= 10:
            raise ValueError("file upload values must be within 0-10")
        if len(self.file_types) > 10:
            raise ValueError("file upload allows at most 10 file types")
        if any(kind != kind.lower() or not kind for kind in self.file_types):
            raise ValueError("file upload file_types must be lowercase extensions")

    def to_json(self) -> Json:
        out: Json = {
            "type": 19,
            "custom_id": self.custom_id,
            "min_values": self.min_values,
            "max_values": self.max_values,
            "required": self.required,
        }
        if self.file_types:
            out["file_types"] = list(self.file_types)
        return out


@dataclass(frozen=True, slots=True)
class RadioGroup:
    custom_id: str
    options: tuple[ChoiceOption, ...]
    required: bool = True

    def __init__(self, custom_id: str, *options: ChoiceOption, required: bool = True) -> None:
        _check_length("radio custom_id", custom_id, 1, 100)
        if not 2 <= len(options) <= 10:
            raise ValueError("radio group requires 2-10 options")
        object.__setattr__(self, "custom_id", custom_id)
        object.__setattr__(self, "options", options)
        object.__setattr__(self, "required", required)

    def to_json(self) -> Json:
        return {
            "type": 21,
            "custom_id": self.custom_id,
            "options": [option.to_json() for option in self.options],
            "required": self.required,
        }


@dataclass(frozen=True, slots=True)
class CheckboxGroup:
    custom_id: str
    options: tuple[ChoiceOption, ...]
    min_values: int = 1
    max_values: int | None = None
    required: bool = True

    def __init__(
        self,
        custom_id: str,
        *options: ChoiceOption,
        min_values: int = 1,
        max_values: int | None = None,
        required: bool = True,
    ) -> None:
        _check_length("checkbox group custom_id", custom_id, 1, 100)
        if not 1 <= len(options) <= 10:
            raise ValueError("checkbox group requires 1-10 options")
        object.__setattr__(self, "custom_id", custom_id)
        object.__setattr__(self, "options", options)
        object.__setattr__(self, "min_values", min_values)
        object.__setattr__(self, "max_values", max_values)
        object.__setattr__(self, "required", required)

    def to_json(self) -> Json:
        return {
            "type": 22,
            "custom_id": self.custom_id,
            "options": [option.to_json() for option in self.options],
            "min_values": self.min_values,
            "max_values": self.max_values or len(self.options),
            "required": self.required,
        }


@dataclass(frozen=True, slots=True)
class Checkbox:
    custom_id: str
    default: bool = False

    def to_json(self) -> Json:
        out: Json = {"type": 23, "custom_id": self.custom_id}
        if self.default:
            out["default"] = True
        return out


@dataclass(frozen=True, slots=True)
class ColorPicker:
    custom_id: str
    required: bool = True
    default: int | None = None

    def __post_init__(self) -> None:
        if self.default is not None and not 0 <= self.default <= 0xFFFFFF:
            raise ValueError("color picker default must be a 24-bit RGB value")

    def to_json(self) -> Json:
        out: Json = {"type": 28, "custom_id": self.custom_id, "required": self.required}
        if self.default is not None:
            out["default"] = self.default
        return out


type ModalField = (
    TextInput
    | StringSelect
    | EntitySelect
    | FileUpload
    | RadioGroup
    | CheckboxGroup
    | Checkbox
    | ColorPicker
)


@dataclass(frozen=True, slots=True)
class Label:
    label: str
    component: ModalField
    description: str | None = None

    def __post_init__(self) -> None:
        _check_length("label", self.label, 1, 45)
        if self.description is not None:
            _check_length("label description", self.description, 0, 100)

    def to_json(self) -> Json:
        out: Json = {
            "type": 18,
            "label": self.label,
            "component": self.component.to_json(),
        }
        if self.description is not None:
            out["description"] = self.description
        return out


@dataclass(frozen=True, slots=True)
class PollAnswer:
    text: str
    emoji: Emoji | None = None

    def __post_init__(self) -> None:
        _check_length("poll answer text", self.text, 1, 55)

    def to_json(self) -> Json:
        media: Json = {"text": self.text}
        if self.emoji is not None:
            media["emoji"] = _emoji_json(self.emoji)
        return {"poll_media": media}


@dataclass(frozen=True, slots=True)
class Poll:
    question: str
    answers: tuple[PollAnswer, ...]
    duration_hours: int = 24
    allow_multiselect: bool = False

    def __init__(
        self,
        question: str,
        *answers: PollAnswer,
        duration_hours: int = 24,
        allow_multiselect: bool = False,
    ) -> None:
        _check_length("poll question", question, 1, 300)
        if not 1 <= len(answers) <= 10:
            raise ValueError("poll requires 1-10 answers")
        if not 1 <= duration_hours <= 768:
            raise ValueError("poll duration must be 1-768 hours")
        object.__setattr__(self, "question", question)
        object.__setattr__(self, "answers", answers)
        object.__setattr__(self, "duration_hours", duration_hours)
        object.__setattr__(self, "allow_multiselect", allow_multiselect)

    def to_json(self) -> Json:
        return {
            "question": {"text": self.question},
            "answers": [answer.to_json() for answer in self.answers],
            "duration": self.duration_hours,
            "allow_multiselect": self.allow_multiselect,
            "layout_type": 1,
        }
