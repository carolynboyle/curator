"""
tests.unit.test_formdef - Unit tests for curator.formdef.

Covers:
  - The real search form: the column list from seanchai.v_search_detail
    (as api.get_field_schema() returned it) plus the shipped
    fieldkit_overrides.yaml gives the expected tabs, controls and order
  - Controls use "type" (not "control"), always carry name and label
  - Optional keys (source, placeholder, help_text, required, readonly) are
    written only when set; layout hints only when the override gave them
  - Fields with a "tab" hint move to their own tab and leave Details
  - The data block: the view always, save_base and grid only when given
  - Summary widget: "field" becomes "name", other keys pass through, and a
    part naming an unknown field raises ConfigError
  - Child tabs reference their curator.yaml entry and require a saved record;
    an entry without id or label raises ConfigError
  - dump() loads back to the same definition and keeps non-ASCII text readable

No database and no app: FieldKit.create() gets a mock connection, and the
other tests build a FieldKit directly.
"""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import yaml
from viewkit.models import FieldDef

from curator.exceptions import ConfigError
from curator.formdef import ExportOptions, FormDefExporter
from curator.web.fieldkit import FieldKit

_SHIPPED_OVERRIDES = (
    Path(__file__).parents[2] / "src" / "curator" / "data" / "fieldkit_overrides.yaml"
)

# api.get_field_schema('seanchai.v_search_detail'), as returned by the live
# database on 2026-11-30.
_SEARCH_COLUMNS = [
    {"name": "source", "position": 1, "data_type": "text"},
    {"name": "search_url", "position": 2, "data_type": "text"},
    {"name": "search_id", "position": 3, "data_type": "character varying"},
    {"name": "search_terms", "position": 4, "data_type": "text"},
    {"name": "county_scope", "position": 5, "data_type": "text"},
    {"name": "year_filter", "position": 6, "data_type": "text"},
    {"name": "result_count", "position": 7, "data_type": "integer"},
    {"name": "status", "position": 8, "data_type": "character varying"},
    {"name": "notes", "position": 9, "data_type": "text"},
    {"name": "searched_at", "position": 10, "data_type": "timestamp with time zone"},
]


def _search_kit() -> FieldKit:
    """Build the real search form's FieldKit from the live column list."""
    db = SimpleNamespace(
        fetch_one=AsyncMock(return_value={"get_field_schema": _SEARCH_COLUMNS})
    )
    return asyncio.run(
        FieldKit.create(
            db, "seanchai.v_search_detail", overrides_path=_SHIPPED_OVERRIDES
        )
    )


def _kit(fields, layout=None) -> FieldKit:
    """A FieldKit built directly, without a database."""
    return FieldKit("test.v_thing_detail", fields, layout=layout)


def _definition(kit, options=None, entity="things") -> dict:
    return FormDefExporter(kit, entity, options or ExportOptions()).definition()


def _tab(definition: dict, tab_id: str) -> dict:
    return next(tab for tab in definition["tabs"] if tab["id"] == tab_id)


# ---------------------------------------------------------------------------
# The real search form
# ---------------------------------------------------------------------------

def test_search_form_tabs_and_control_order():
    definition = _definition(_search_kit(), entity="searches")

    assert [tab["id"] for tab in definition["tabs"]] == ["details", "notes"]
    assert [c["name"] for c in _tab(definition, "details")["controls"]] == [
        "source", "search_url", "search_id", "search_terms", "county_scope",
        "year_filter", "result_count", "status", "searched_at",
    ]
    assert [c["name"] for c in _tab(definition, "notes")["controls"]] == ["notes"]


def test_search_form_control_details_match_the_overrides():
    controls = {
        c["name"]: c
        for c in _tab(_definition(_search_kit(), entity="searches"), "details")["controls"]
    }

    assert controls["search_id"] == {
        "name": "search_id",
        "type": "text",
        "label": "Search ID",
        "placeholder": "Assigned on save",
        "readonly": True,
        "row": "identity",
        "flex": 2,
    }
    assert controls["search_terms"]["type"] == "textarea"
    assert controls["search_terms"]["rows"] == 2
    assert controls["result_count"]["type"] == "number"
    assert controls["searched_at"]["row"] == "outcome"


def test_search_form_data_block_names_the_view():
    definition = _definition(_search_kit(), entity="searches")

    assert definition["form"] == "searches"
    assert definition["entity"] == "searches"
    assert definition["data"] == {"view": "seanchai.v_search_detail"}


# ---------------------------------------------------------------------------
# Controls
# ---------------------------------------------------------------------------

def test_control_uses_type_key_and_always_has_name_and_label():
    kit = _kit([FieldDef(name="target_date", label="Target Date", field_type="date")])

    control = _tab(_definition(kit), "details")["controls"][0]

    assert control == {"name": "target_date", "type": "date", "label": "Target Date"}
    assert "control" not in control


def test_optional_keys_are_written_only_when_set():
    kit = _kit([
        FieldDef(
            name="status_id", label="Status", field_type="select",
            source="project_statuses", placeholder="Pick one",
            help_text="Where it stands", required=True, readonly=True,
        ),
        FieldDef(name="plain", label="Plain"),
    ])

    controls = _tab(_definition(kit), "details")["controls"]

    assert controls[0] == {
        "name": "status_id", "type": "select", "label": "Status",
        "source": "project_statuses", "placeholder": "Pick one",
        "help_text": "Where it stands", "required": True, "readonly": True,
    }
    assert controls[1] == {"name": "plain", "type": "text", "label": "Plain"}


def test_layout_hints_carry_over_and_unset_ones_are_absent():
    kit = _kit(
        [FieldDef(name="county", label="County"), FieldDef(name="state", label="State")],
        layout={
            "county": {"row": "location", "flex": 3},
            "state": {"row": "location", "maxlength": 50},
        },
    )

    controls = _tab(_definition(kit), "details")["controls"]

    assert controls[0]["row"] == "location" and controls[0]["flex"] == 3
    assert "maxlength" not in controls[0]
    assert controls[1]["maxlength"] == 50
    assert "flex" not in controls[1]


def test_hidden_control_keeps_its_row_hint():
    kit = _kit(
        [FieldDef(name="type_code", label="Type Code", field_type="hidden")],
        layout={"type_code": {"row": "identity"}},
    )

    control = _tab(_definition(kit), "details")["controls"][0]

    assert control["type"] == "hidden"
    assert control["row"] == "identity"


# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------

def test_tab_hinted_field_leaves_details_and_gets_its_own_tab():
    kit = _kit(
        [FieldDef(name="name", label="Name"),
         FieldDef(name="notes", label="Notes", field_type="textarea")],
        layout={"notes": {"tab": "Notes"}},
    )

    definition = _definition(kit)

    assert [c["name"] for c in _tab(definition, "details")["controls"]] == ["name"]
    notes = _tab(definition, "notes")
    assert notes["label"] == "Notes"
    assert [c["name"] for c in notes["controls"]] == ["notes"]


def test_tab_hint_is_not_repeated_on_the_control():
    kit = _kit(
        [FieldDef(name="notes", label="Notes", field_type="textarea")],
        layout={"notes": {"tab": "Notes", "rows": 14}},
    )

    control = _tab(_definition(kit), "notes")["controls"][0]

    assert "tab" not in control
    assert control["rows"] == 14


# ---------------------------------------------------------------------------
# Header, data and child tabs
# ---------------------------------------------------------------------------

def test_data_block_adds_save_base_and_grid_only_when_given():
    kit = _kit([FieldDef(name="name", label="Name")])
    options = ExportOptions(
        save_base="/seanchai/searches",
        grid={"refresh": "_refreshSearchesGrid", "update": "_updateSearchesRow"},
        actions="detail_panel",
    )

    definition = _definition(kit, options)

    assert definition["data"] == {
        "view": "test.v_thing_detail",
        "save_base": "/seanchai/searches",
        "grid": {"refresh": "_refreshSearchesGrid", "update": "_updateSearchesRow"},
    }
    assert definition["actions"] == "detail_panel"
    assert "actions" not in _definition(kit)


def test_title_defaults_to_the_entity_in_title_case():
    kit = _kit([FieldDef(name="name", label="Name")])

    assert _definition(kit, entity="crew_roles")["title"] == "Crew Roles"
    assert _definition(kit, ExportOptions(title="Search"))["title"] == "Search"


def test_summary_becomes_a_header_widget_naming_controls():
    summary = {
        "separator": " · ",
        "parts": [
            {"field": "source"},
            {"field": "county_scope", "last_segment": "→"},
        ],
    }

    definition = _definition(
        _search_kit(), ExportOptions(summary=summary), entity="searches"
    )

    assert _tab(definition, "details")["header"] == [{
        "widget": "summary",
        "separator": " · ",
        "parts": [
            {"name": "source"},
            {"name": "county_scope", "last_segment": "→"},
        ],
    }]


def test_summary_part_naming_an_unknown_field_raises():
    options = ExportOptions(summary={"parts": [{"field": "no_such_field"}]})

    with pytest.raises(ConfigError, match="no_such_field"):
        _definition(_search_kit(), options, entity="searches")


def test_details_tab_has_no_header_without_a_summary():
    assert "header" not in _tab(_definition(_search_kit(), entity="searches"), "details")


def test_child_tabs_reference_their_config_and_need_a_saved_record():
    options = ExportOptions(
        list_edit_tabs=[{"id": "documents", "label": "Documents", "noun": "document"}],
        link_grid_tabs=[{"id": "records", "label": "Records"}],
    )

    definition = _definition(_search_kit(), options, entity="searches")

    assert definition["tabs"][-2:] == [
        {"id": "documents", "label": "Documents", "widget": "list_edit",
         "ref": "list_edit_tabs.searches.documents", "requires_saved_record": True},
        {"id": "records", "label": "Records", "widget": "link_grid",
         "ref": "link_grid_tabs.searches.records", "requires_saved_record": True},
    ]


def test_child_tab_without_an_id_or_label_raises():
    options = ExportOptions(link_grid_tabs=[{"id": "records"}])

    with pytest.raises(ConfigError, match="label"):
        _definition(_search_kit(), options, entity="searches")


# ---------------------------------------------------------------------------
# dump()
# ---------------------------------------------------------------------------

def test_dump_loads_back_to_the_same_definition():
    exporter = FormDefExporter(
        _search_kit(), "searches",
        ExportOptions(
            title="Search", save_base="/seanchai/searches", actions="detail_panel",
            summary={"separator": " · ", "parts": [{"field": "county_scope",
                                                      "last_segment": "→"}]},
            link_grid_tabs=[{"id": "records", "label": "Records"}],
        ),
    )

    assert yaml.safe_load(exporter.dump()) == exporter.definition()


def test_dump_keeps_non_ascii_text_readable_and_keys_in_order():
    exporter = FormDefExporter(
        _search_kit(), "searches",
        ExportOptions(summary={"separator": " · ",
                               "parts": [{"field": "county_scope",
                                          "last_segment": "→"}]}),
    )

    text = exporter.dump()

    assert "→" in text and "\\u" not in text
    assert text.startswith("# searches form definition")
    assert text.index("form:") < text.index("title:") < text.index("data:") < text.index("tabs:")
