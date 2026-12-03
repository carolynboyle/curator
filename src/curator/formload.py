"""
curator.formload - Build a form's FieldKit from an explicit form file.

fieldkit (curator.web.fieldkit) builds a form from the database view's
columns plus fieldkit_overrides.yaml. A form file lists every control
itself instead (see curator.formdef, which writes them, and
src/curator/data/forms/searches.yaml for the shape). This module reads
such a file and builds the same FieldKit object fieldkit would, so the
panel route and templates take it without any change:

    kit = await build_fieldkit(db, "searches", "seanchai.v_search_detail")

The form file is used when one exists, otherwise fieldkit builds the form
from the database as before. Lookup order, first match wins:

    User copy:     ~/.config/curator/forms/<entity>.yaml
    Shipped file:  curator/data/forms/<entity>.yaml

A user copy replaces the shipped file whole; the two are never merged.

What is read from the file today: the controls on the Details tab and on
every other tab that lists controls (those tabs become FieldKit.tab_panes),
with each control's type, label, flags and layout hints. Not read yet: the
summary header, the tabs that hold a widget (link grid, list-and-edit), the
actions preset and the data block's save URL and grid hooks. The panel
still gets those from curator.yaml, the template and the JavaScript.

Problems with the file raise ConfigError; a control naming a column the
view does not have, or a lookup source that does not resolve, raises
FieldSchemaError. Both are meant to stop startup, like fieldkit's own
errors (see curator.exceptions.FieldSchemaError).
"""

from pathlib import Path
from typing import NamedTuple, Optional

import yaml

from dbkit.connection import AsyncDBConnection
from viewkit.models import FieldDef

from curator.exceptions import ConfigError, FieldSchemaError
from curator.formdef import CONTROL_LAYOUT_KEYS, DETAILS_TAB_ID
from curator.web.fieldkit import FieldKit


_SHIPPED_FORMS_DIR = Path(__file__).parent / "data" / "forms"
_USER_FORMS_DIR = Path.home() / ".config" / "curator" / "forms"

# Every key a control may carry. Anything else is a typo and is refused,
# because an ignored "placholder" would otherwise fail silently.
_CONTROL_KEYS = frozenset(
    {"name", "type", "label", "source", "placeholder", "help_text", "required", "readonly"}
    | set(CONTROL_LAYOUT_KEYS)
)


class FormParts(NamedTuple):
    """What a form file contributes to a FieldKit, before any database check."""

    view_name: str
    fields: list[FieldDef]
    layout: dict
    title: Optional[str] = None


def form_file_path(
    entity: str,
    shipped_dir: Optional[Path] = None,
    user_dir: Optional[Path] = None,
) -> Optional[Path]:
    """
    Find the form file for an entity.

    Args:
        entity:      Entity name, e.g. "searches".
        shipped_dir: Override the shipped directory (tests).
        user_dir:    Override the user directory (tests).

    Returns:
        The user copy if there is one, else the shipped file, else None.
    """
    directories = (user_dir or _USER_FORMS_DIR, shipped_dir or _SHIPPED_FORMS_DIR)
    for directory in directories:
        path = directory / f"{entity}.yaml"
        if path.is_file():
            return path
    return None


def read_definition(path: Path) -> dict:
    """
    Read one form file.

    Raises:
        ConfigError: If the file cannot be read, is not valid YAML, or is
                     not a mapping at the top level.
    """
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"{path}: cannot read form file: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: a form file must be a mapping with form, data and tabs.")
    return data


def parse_definition(data: dict, entity: str, origin: str) -> FormParts:
    """
    Turn a form file's contents into FieldDefs and layout hints.

    Controls are collected in file order: the Details tab's first when it
    comes first, as exported. A tab with controls other than "details"
    becomes a field tab, labelled with the tab's label. A tab without
    controls (a widget tab) is checked for id and label and otherwise
    skipped.

    Args:
        data:   The parsed YAML mapping.
        entity: The entity this file is for; the file's "form" must match.
        origin: The file path, for error messages.

    Raises:
        ConfigError: For any structural problem, an unknown control key,
                     a missing name/type/label, a duplicate control name,
                     or a type FieldDef refuses.
    """
    if data.get("form") != entity:
        raise ConfigError(f"{origin}: 'form' is {data.get('form')!r}, expected {entity!r}.")

    view_name = _view_name(data, origin)
    tabs = data.get("tabs")
    if not isinstance(tabs, list) or not tabs:
        raise ConfigError(f"{origin}: 'tabs' must be a non-empty list.")

    fields: list[FieldDef] = []
    layout: dict = {}
    tab_ids: set = set()
    for tab in tabs:
        tab_id, tab_label = _tab_identity(tab, tab_ids, origin)
        for control in tab.get("controls") or []:
            pane = None if tab_id == DETAILS_TAB_ID else tab_label
            field, hints = _build_control(control, pane, origin)
            if any(existing.name == field.name for existing in fields):
                raise ConfigError(f"{origin}: control {field.name!r} appears more than once.")
            fields.append(field)
            if hints:
                layout[field.name] = hints

    return FormParts(view_name, fields, layout, _title(data, origin))


def _view_name(data: dict, origin: str) -> str:
    """Return data.view, which every form file must name."""
    block = data.get("data")
    view_name = block.get("view") if isinstance(block, dict) else None
    if not view_name or not isinstance(view_name, str):
        raise ConfigError(f"{origin}: 'data' needs a 'view' (e.g. seanchai.v_search_detail).")
    return view_name


def _title(data: dict, origin: str) -> Optional[str]:
    """Return the form's optional title (the entity's singular name), or None."""
    title = data.get("title")
    if title is not None and not (isinstance(title, str) and title.strip()):
        raise ConfigError(f"{origin}: 'title' must be a non-empty string.")
    return title


def _tab_identity(tab, seen_ids: set, origin: str) -> tuple[str, str]:
    """Return (id, label) for one tab, checking both are present and the id is new."""
    if not isinstance(tab, dict):
        raise ConfigError(f"{origin}: each tab must be a mapping with id and label.")
    tab_id, label = tab.get("id"), tab.get("label")
    if not tab_id or not label:
        raise ConfigError(f"{origin}: every tab needs an 'id' and a 'label' (got {tab!r}).")
    if tab_id in seen_ids:
        raise ConfigError(f"{origin}: tab id {tab_id!r} appears more than once.")
    seen_ids.add(tab_id)
    return tab_id, label


def _build_control(control, pane_label: Optional[str], origin: str) -> tuple[FieldDef, dict]:
    """
    Build one FieldDef and its layout entry from a control mapping.

    Args:
        control:    One item of a tab's "controls" list.
        pane_label: The tab label when the control lives on a field tab
                    (becomes the layout "tab" hint), None for Details.
        origin:     The file path, for error messages.
    """
    if not isinstance(control, dict):
        raise ConfigError(f"{origin}: each control must be a mapping (got {control!r}).")
    name = control.get("name")
    unknown = sorted(set(control) - _CONTROL_KEYS)
    if unknown:
        raise ConfigError(
            f"{origin}: control {name!r} has unknown key(s): {', '.join(unknown)}. "
            f"Allowed: {', '.join(sorted(_CONTROL_KEYS))}."
        )
    for key in ("name", "type", "label"):
        if not control.get(key):
            raise ConfigError(f"{origin}: control {name!r} is missing '{key}'.")

    hints = {key: control[key] for key in CONTROL_LAYOUT_KEYS if key in control}
    _check_hint_values(name, hints, origin)
    if pane_label is not None:
        hints["tab"] = pane_label

    try:
        field = FieldDef(
            name=name,
            label=control["label"],
            field_type=control["type"],
            required=bool(control.get("required", False)),
            readonly=bool(control.get("readonly", False)),
            source=control.get("source"),
            placeholder=control.get("placeholder"),
            help_text=control.get("help_text"),
        )
    except ValueError as exc:
        raise ConfigError(f"{origin}: {exc}") from exc
    return field, hints


def _check_hint_values(name: str, hints: dict, origin: str) -> None:
    """rows and maxlength must be whole numbers, flex a number; all above zero."""
    for key, kinds in (("rows", (int,)), ("maxlength", (int,)), ("flex", (int, float))):
        if key not in hints:
            continue
        value = hints[key]
        if isinstance(value, bool) or not isinstance(value, kinds) or value <= 0:
            raise ConfigError(
                f"{origin}: control {name!r} has {key}: {value!r}; "
                f"it must be a positive number."
            )


async def load_form_kit(
    db: AsyncDBConnection,
    entity: str,
    view_name: str,
    shipped_dir: Optional[Path] = None,
    user_dir: Optional[Path] = None,
) -> Optional[FieldKit]:
    """
    Build a FieldKit from the entity's form file, or None when it has none.

    Args:
        db:          Open connection, for the column and lookup checks.
        entity:      Entity name, e.g. "searches".
        view_name:   The view app.py wires to this entity; the file's
                     data.view must be the same.
        shipped_dir: Override the shipped directory (tests).
        user_dir:    Override the user directory (tests).

    Raises:
        ConfigError:       The file is malformed, or names another view.
        FieldSchemaError:  A control names a column the view lacks, or a
                           select's source does not resolve.
    """
    path = form_file_path(entity, shipped_dir, user_dir)
    if path is None:
        return None

    origin = str(path)
    parts = parse_definition(read_definition(path), entity, origin)
    if parts.view_name != view_name:
        raise ConfigError(
            f"{origin}: data.view is {parts.view_name!r} but the app wires "
            f"{entity!r} to {view_name!r}."
        )

    columns = await FieldKit.fetch_schema(db, view_name)
    known = {column["name"] for column in columns}
    missing = [field.name for field in parts.fields if field.name not in known]
    if missing:
        raise FieldSchemaError(
            f"{origin}: control(s) {', '.join(missing)} are not columns of "
            f"view '{view_name}'. Check the names against api.get_field_schema()."
        )

    await FieldKit.validate_sources(db, view_name, parts.fields)
    options = await FieldKit.load_options(db, parts.fields)
    return FieldKit(view_name, parts.fields, options, parts.layout, parts.title)


async def build_fieldkit(
    db: AsyncDBConnection,
    entity: str,
    view_name: str,
    shipped_dir: Optional[Path] = None,
    user_dir: Optional[Path] = None,
) -> FieldKit:
    """
    Build an entity's FieldKit: from its form file if it has one, else from
    the database view and fieldkit_overrides.yaml (FieldKit.create).
    """
    kit = await load_form_kit(db, entity, view_name, shipped_dir, user_dir)
    if kit is not None:
        return kit
    return await FieldKit.create(db, view_name)
