"""
curator.formdef - Export a form's current definition as explicit YAML.

fieldkit builds a form's field list from three places: the database view's
columns, the fieldkit override YAML, and (for tabs) hints inside that YAML.
This module turns a built FieldKit into one self-contained form definition
that lists every control explicitly:

    form: searches
    title: Search
    entity: searches
    data:
      view: seanchai.v_search_detail
    tabs:
      - id: details
        label: Details
        controls:
          - {name: source, type: text, label: Source, ...}

It only describes. It reads nothing but the FieldKit and the options it is
given, never the database, and it does not guess wiring it cannot see: the
save URL, the grid hooks and the summary widget live in JavaScript and other
config today, so the caller passes them in through ExportOptions and they are
left out when absent.

Not exported: tabs that the panel template hard-codes per entity (a project's
Tasks and Contacts, a contact's Emails and Phones). They are not described by
any config, so there is nothing to export.

Usage:
    from curator.formdef import ExportOptions, FormDefExporter

    exporter = FormDefExporter(kit, "searches", ExportOptions(title="Search"))
    print(exporter.dump())

The command line wrapper is scripts/export_form.py.
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

import yaml

from curator.exceptions import ConfigError

if TYPE_CHECKING:
    from curator.web.fieldkit import FieldKit


# What _detail_panel_content.html renders for the first tab today. Written
# out here so the exported file says so explicitly.
DETAILS_TAB_ID = "details"
DETAILS_TAB_LABEL = "Details"

# Layout hints fieldkit keeps in FieldKit.layout that stay on the control.
# "tab" is not one of them: it decides which tab holds the control, so the
# export expresses it by putting the control in that tab's list.
_CONTROL_LAYOUT_KEYS = ("rows", "maxlength", "row", "flex")

# Where each kind of child tab is configured in curator.yaml, in the order the
# panel template renders them.
_CHILD_TAB_KINDS = (
    ("list_edit", "list_edit_tabs"),
    ("link_grid", "link_grid_tabs"),
)


@dataclass(frozen=True)
class ExportOptions:  # pylint: disable=too-few-public-methods
    # A plain holder for what the caller knows and fieldkit does not.
    """
    Wiring the exporter cannot see from the FieldKit alone.

    Attributes:
        title:          Form title. Defaults to the entity name in Title Case.
        save_base:      URL the form saves to ({save_base}/save).
        grid:           Grid hook names, e.g. {"refresh": "...", "update": "..."}.
        actions:        Name of the button preset in forms.yaml.
        summary:        The summary widget's config section (for example
                        seanchai.search_summary), or None for no summary.
        list_edit_tabs: This entity's entries from curator.yaml's
                        list_edit_tabs section.
        link_grid_tabs: This entity's entries from curator.yaml's
                        link_grid_tabs section.
    """

    title: Optional[str] = None
    save_base: Optional[str] = None
    grid: dict = field(default_factory=dict)
    actions: Optional[str] = None
    summary: Optional[dict] = None
    list_edit_tabs: list = field(default_factory=list)
    link_grid_tabs: list = field(default_factory=list)


class FormDefExporter:
    """
    Builds the explicit form definition for one entity from its FieldKit.

    Args:
        kit:     A built FieldKit (fields, layout and tab_panes are read).
        entity:  Entity name, e.g. "searches". Becomes the form name.
        options: Wiring the FieldKit does not carry.
    """

    def __init__(self, kit: "FieldKit", entity: str, options: ExportOptions):
        self._kit = kit
        self._entity = entity
        self._options = options

    # -- Public interface -----------------------------------------------------

    def definition(self) -> dict:
        """
        Return the form definition as a plain dict, keys in file order.

        Raises:
            ConfigError: If a child tab entry lacks an id or label, or a
                         summary part names a field the form does not have.
        """
        options = self._options
        data = {"view": self._kit.view_name}
        if options.save_base:
            data["save_base"] = options.save_base
        if options.grid:
            data["grid"] = dict(options.grid)

        definition = {
            "form": self._entity,
            "title": options.title or self._entity.replace("_", " ").title(),
            "entity": self._entity,
            "data": data,
        }
        if options.actions:
            definition["actions"] = options.actions
        definition["tabs"] = (
            [self._details_tab()] + self._field_tabs() + self._child_tabs()
        )
        return definition

    def dump(self) -> str:
        """Return the definition as YAML text, with a short header comment."""
        header = (
            f"# {self._entity} form definition\n"
            f"# Generated by curator.formdef from {self._kit.view_name}.\n"
        )
        body = yaml.safe_dump(
            self.definition(),
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
            width=100,
        )
        return header + body

    # -- Internal -------------------------------------------------------------

    def _details_tab(self) -> dict:
        """The Details tab: every field that no tab hint moved elsewhere."""
        tab = {"id": DETAILS_TAB_ID, "label": DETAILS_TAB_LABEL}
        header = self._header()
        if header:
            tab["header"] = header
        tab["controls"] = [
            self._control(fielddef)
            for fielddef in self._kit.fields
            if "tab" not in self._kit.layout.get(fielddef.name, {})
        ]
        return tab

    def _field_tabs(self) -> list[dict]:
        """One tab per fieldkit "tab" hint label, in order of appearance."""
        return [
            {
                "id": pane["slug"],
                "label": pane["label"],
                "controls": [self._control(fielddef) for fielddef in pane["fields"]],
            }
            for pane in self._kit.tab_panes
        ]

    def _control(self, fielddef) -> dict:
        """One control. Optional keys are written only when they are set."""
        control = {
            "name": fielddef.name,
            "type": fielddef.field_type,
            "label": fielddef.label,
        }
        optional = (
            ("source", fielddef.source),
            ("placeholder", fielddef.placeholder),
            ("help_text", fielddef.help_text),
            ("required", fielddef.required),
            ("readonly", fielddef.readonly),
        )
        control.update({key: value for key, value in optional if value})

        hints = self._kit.layout.get(fielddef.name, {})
        control.update(
            {key: hints[key] for key in _CONTROL_LAYOUT_KEYS if key in hints}
        )
        return control

    def _header(self) -> list[dict]:
        """The summary widget, if one was given; each part names a control."""
        summary = self._options.summary
        if not summary:
            return []

        known = {fielddef.name for fielddef in self._kit.fields}
        parts = []
        for part in summary.get("parts") or []:
            name = part.get("field")
            if name not in known:
                raise ConfigError(
                    f"Summary part {part!r} names field {name!r}, which is "
                    f"not in {self._kit.view_name}."
                )
            item = {"name": name}
            item.update({key: value for key, value in part.items() if key != "field"})
            parts.append(item)

        widget = {"widget": "summary"}
        widget.update({key: value for key, value in summary.items() if key != "parts"})
        widget["parts"] = parts
        return [widget]

    def _child_tabs(self) -> list[dict]:
        """List-and-edit and link-grid tabs, referenced by their config path."""
        tabs = []
        for widget, section in _CHILD_TAB_KINDS:
            for entry in getattr(self._options, section):
                missing = [key for key in ("id", "label") if not entry.get(key)]
                if missing:
                    raise ConfigError(
                        f"{section} entry {entry!r} for {self._entity!r} is "
                        f"missing {', '.join(missing)}."
                    )
                tabs.append({
                    "id": entry["id"],
                    "label": entry["label"],
                    "widget": widget,
                    "ref": f"{section}.{self._entity}.{entry['id']}",
                    "requires_saved_record": True,
                })
        return tabs
