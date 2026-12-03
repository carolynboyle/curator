"""
tests.unit.test_formload - Unit tests for curator.formload.

Covers:
  - Parity: the shipped searches.yaml builds the same form as fieldkit does
    from the live view columns plus fieldkit_overrides.yaml (fields, lines,
    tab panes, layout, options) — the check that makes switching the search
    form over safe
  - File lookup: a user copy beats the shipped file and replaces it whole;
    no file means fieldkit builds the form from the database as before
  - Reading: bad YAML and a non-mapping file raise ConfigError
  - Parsing: a form for another entity, no view, no tabs, tabs without id or
    label, duplicate tab ids, unknown control keys, missing name/type/label,
    an invalid type, a select without a source, duplicate controls and bad
    layout values all raise ConfigError; widget tabs are skipped
  - Database checks: a data.view the app does not wire, a control that is not
    a column of the view, and an unresolved select source stop startup;
    a select's options are loaded and cached by source

No database and no app: the connection is a mock that answers
api.get_field_schema() and api.get_lookup().
"""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import yaml

from curator.exceptions import ConfigError, FieldSchemaError
from curator.formload import (
    build_fieldkit,
    form_file_path,
    load_form_kit,
    parse_definition,
    read_definition,
)
from curator.web.fieldkit import FieldKit

_DATA_DIR = Path(__file__).parents[2] / "src" / "curator" / "data"
_SHIPPED_OVERRIDES = _DATA_DIR / "fieldkit_overrides.yaml"
_SHIPPED_FORMS = _DATA_DIR / "forms"

_SEARCH_VIEW = "seanchai.v_search_detail"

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

_THING_VIEW = "test.v_thing_detail"
_THING_COLUMNS = [
    {"name": "title", "position": 1, "data_type": "character varying"},
    {"name": "kind_id", "position": 2, "data_type": "integer"},
    {"name": "body", "position": 3, "data_type": "text"},
]


def _mock_db(columns, lookups=None):
    """A connection that answers get_field_schema and get_lookup by SQL."""
    lookups = lookups or {}

    async def _fetch_one(sql, params):
        if "get_field_schema" in sql:
            return {"get_field_schema": columns}
        if "get_lookup" in sql:
            return {"get_lookup": lookups.get(params[0])}
        raise AssertionError(f"Unexpected SQL passed to mock db: {sql}")

    return SimpleNamespace(fetch_one=AsyncMock(side_effect=_fetch_one))


def _run(coro):
    return asyncio.run(coro)


def _form(tabs, entity="things", view=_THING_VIEW) -> dict:
    return {"form": entity, "data": {"view": view}, "tabs": tabs}


def _details(*controls) -> dict:
    return {"id": "details", "label": "Details", "controls": list(controls)}


def _text(name, **extra) -> dict:
    return {"name": name, "type": "text", "label": name.title(), **extra}


def _write_form(directory: Path, data: dict, entity="things") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{entity}.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def _parse(data: dict, entity="things"):
    return parse_definition(data, entity, "things.yaml")


def _load(tmp_path, data, columns=None, lookups=None, view=_THING_VIEW):
    """Write data as the user copy of "things" and load it."""
    _write_form(tmp_path / "user", data)
    db = _mock_db(columns or _THING_COLUMNS, lookups)
    return _run(
        load_form_kit(db, "things", view, tmp_path / "shipped", tmp_path / "user")
    )


# ---------------------------------------------------------------------------
# Parity with fieldkit
# ---------------------------------------------------------------------------

class TestSearchParity:
    """The shipped searches.yaml must build what fieldkit builds today."""

    @staticmethod
    def _both(tmp_path):
        db = _mock_db(_SEARCH_COLUMNS)
        from_file = _run(
            load_form_kit(db, "searches", _SEARCH_VIEW, _SHIPPED_FORMS, tmp_path / "none")
        )
        from_db = _run(
            FieldKit.create(db, _SEARCH_VIEW, overrides_path=_SHIPPED_OVERRIDES)
        )
        return from_file, from_db

    def test_file_is_found_and_used(self, tmp_path):
        from_file, _ = self._both(tmp_path)
        assert from_file is not None
        assert from_file.view_name == _SEARCH_VIEW

    def test_same_fields(self, tmp_path):
        from_file, from_db = self._both(tmp_path)
        assert sorted(from_file.fields, key=lambda f: f.name) == sorted(
            from_db.fields, key=lambda f: f.name
        )

    def test_same_lines_in_the_details_form(self, tmp_path):
        from_file, from_db = self._both(tmp_path)
        assert from_file.field_rows == from_db.field_rows

    def test_same_tab_panes(self, tmp_path):
        from_file, from_db = self._both(tmp_path)
        assert from_file.tab_panes == from_db.tab_panes

    def test_same_layout_hints(self, tmp_path):
        from_file, from_db = self._both(tmp_path)
        assert from_file.layout == from_db.layout

    def test_same_options(self, tmp_path):
        from_file, from_db = self._both(tmp_path)
        assert from_file.options == from_db.options


# ---------------------------------------------------------------------------
# Which file is used
# ---------------------------------------------------------------------------

class TestFileLookup:
    def test_no_file_returns_none(self, tmp_path):
        assert form_file_path("things", tmp_path / "a", tmp_path / "b") is None

    def test_shipped_file_is_found(self, tmp_path):
        path = _write_form(tmp_path / "shipped", _form([_details(_text("title"))]))
        assert form_file_path("things", tmp_path / "shipped", tmp_path / "user") == path

    def test_user_copy_beats_the_shipped_file(self, tmp_path):
        _write_form(tmp_path / "shipped", _form([_details(_text("title"))]))
        user = _write_form(tmp_path / "user", _form([_details(_text("body"))]))
        assert form_file_path("things", tmp_path / "shipped", tmp_path / "user") == user

    def test_user_copy_replaces_the_shipped_file_whole(self, tmp_path):
        _write_form(
            tmp_path / "shipped", _form([_details(_text("title"), _text("body"))])
        )
        _write_form(tmp_path / "user", _form([_details(_text("title"))]))
        db = _mock_db(_THING_COLUMNS)
        kit = _run(
            build_fieldkit(db, "things", _THING_VIEW, tmp_path / "shipped", tmp_path / "user")
        )
        assert [field.name for field in kit.fields] == ["title"]

    def test_without_a_file_fieldkit_builds_from_the_database(self, tmp_path):
        db = _mock_db([{"name": "title", "position": 1, "data_type": "character varying"}])
        kit = _run(
            build_fieldkit(db, "things", _THING_VIEW, tmp_path / "a", tmp_path / "b")
        )
        assert [(f.name, f.field_type) for f in kit.fields] == [("title", "text")]

    def test_the_kit_carries_the_files_title(self, tmp_path):
        data = _form([_details(_text("title"))])
        data["title"] = "Thing"
        assert _load(tmp_path, data).title == "Thing"

    def test_a_kit_built_from_the_database_has_no_title(self, tmp_path):
        db = _mock_db([{"name": "title", "position": 1, "data_type": "character varying"}])
        kit = _run(
            build_fieldkit(db, "things", _THING_VIEW, tmp_path / "a", tmp_path / "b")
        )
        assert kit.title is None

    def test_with_a_file_the_file_wins(self, tmp_path):
        kit = _load(tmp_path, _form([_details(_text("title", flex=2))]))
        assert kit.layout == {"title": {"flex": 2}}


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

class TestReadDefinition:
    def test_bad_yaml_raises_config_error(self, tmp_path):
        path = tmp_path / "things.yaml"
        path.write_text("form: [unclosed", encoding="utf-8")
        with pytest.raises(ConfigError, match="cannot read form file"):
            read_definition(path)

    def test_non_mapping_raises_config_error(self, tmp_path):
        path = tmp_path / "things.yaml"
        path.write_text("- just\n- a list\n", encoding="utf-8")
        with pytest.raises(ConfigError, match="must be a mapping"):
            read_definition(path)

    def test_valid_file_is_returned_as_a_dict(self, tmp_path):
        path = _write_form(tmp_path, _form([_details(_text("title"))]))
        assert read_definition(path)["form"] == "things"


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

class TestParseStructure:
    def test_form_for_another_entity_is_refused(self):
        with pytest.raises(ConfigError, match="expected 'things'"):
            _parse(_form([_details(_text("title"))], entity="other"))

    def test_missing_view_is_refused(self):
        data = _form([_details(_text("title"))])
        del data["data"]["view"]
        with pytest.raises(ConfigError, match="needs a 'view'"):
            _parse(data)

    def test_missing_data_block_is_refused(self):
        data = _form([_details(_text("title"))])
        del data["data"]
        with pytest.raises(ConfigError, match="needs a 'view'"):
            _parse(data)

    @pytest.mark.parametrize("tabs", [None, [], "details"])
    def test_tabs_must_be_a_non_empty_list(self, tabs):
        with pytest.raises(ConfigError, match="non-empty list"):
            _parse(_form(tabs))

    @pytest.mark.parametrize("tab", [{"id": "details"}, {"label": "Details"}, "details"])
    def test_every_tab_needs_id_and_label(self, tab):
        with pytest.raises(ConfigError, match="tab"):
            _parse(_form([tab]))

    def test_duplicate_tab_id_is_refused(self):
        with pytest.raises(ConfigError, match="'details' appears more than once"):
            _parse(_form([_details(_text("title")), _details(_text("body"))]))

    def test_title_is_carried_through(self):
        data = _form([_details(_text("title"))])
        data["title"] = "Thing"
        assert _parse(data).title == "Thing"

    def test_title_is_optional(self):
        assert _parse(_form([_details(_text("title"))])).title is None

    @pytest.mark.parametrize("title", ["", "  ", 5, ["Thing"]])
    def test_title_must_be_a_non_empty_string(self, title):
        data = _form([_details(_text("title"))])
        data["title"] = title
        with pytest.raises(ConfigError, match="'title' must be a non-empty string"):
            _parse(data)

    def test_widget_tabs_are_skipped(self):
        parts = _parse(_form([
            _details(_text("title")),
            {"id": "records", "label": "Records", "widget": "link_grid"},
        ]))
        assert [field.name for field in parts.fields] == ["title"]
        assert parts.layout == {}


class TestParseControls:
    def test_controls_become_fielddefs_in_file_order(self):
        parts = _parse(_form([_details(
            _text("title", placeholder="p", help_text="h", required=True),
            {"name": "body", "type": "textarea", "label": "Body", "readonly": True},
        )]))
        title, body = parts.fields
        assert (title.name, title.field_type, title.label) == ("title", "text", "Title")
        assert (title.placeholder, title.help_text, title.required) == ("p", "h", True)
        assert (body.field_type, body.readonly) == ("textarea", True)
        assert parts.view_name == _THING_VIEW

    def test_layout_hints_are_kept_and_empty_ones_left_out(self):
        parts = _parse(_form([_details(
            _text("title", row="a", flex=2, maxlength=40),
            {"name": "body", "type": "textarea", "label": "Body", "rows": 3},
            _text("plain"),
        )]))
        assert parts.layout == {
            "title": {"maxlength": 40, "row": "a", "flex": 2},
            "body": {"rows": 3},
        }

    def test_controls_on_other_tabs_get_the_tab_hint(self):
        parts = _parse(_form([
            _details(_text("title")),
            {"id": "notes", "label": "Notes", "controls": [
                {"name": "body", "type": "textarea", "label": "Body", "rows": 5}
            ]},
        ]))
        assert parts.layout == {"body": {"rows": 5, "tab": "Notes"}}
        assert "title" not in parts.layout

    def test_unknown_key_is_refused_by_name(self):
        with pytest.raises(ConfigError, match="placholder"):
            _parse(_form([_details(_text("title", placholder="x"))]))

    @pytest.mark.parametrize("missing", ["name", "type", "label"])
    def test_name_type_and_label_are_required(self, missing):
        control = _text("title")
        del control[missing]
        with pytest.raises(ConfigError, match=f"missing '{missing}'"):
            _parse(_form([_details(control)]))

    def test_invalid_type_is_refused(self):
        control = {"name": "title", "type": "listbox", "label": "Title"}
        with pytest.raises(ConfigError, match="invalid field_type 'listbox'"):
            _parse(_form([_details(control)]))

    def test_select_without_source_is_refused(self):
        control = {"name": "kind_id", "type": "select", "label": "Kind"}
        with pytest.raises(ConfigError, match="requires a 'source'"):
            _parse(_form([_details(control)]))

    def test_duplicate_control_is_refused_even_across_tabs(self):
        with pytest.raises(ConfigError, match="'title' appears more than once"):
            _parse(_form([
                _details(_text("title")),
                {"id": "more", "label": "More", "controls": [_text("title")]},
            ]))

    def test_control_must_be_a_mapping(self):
        with pytest.raises(ConfigError, match="must be a mapping"):
            _parse(_form([_details("title")]))

    @pytest.mark.parametrize(
        "hint", [{"rows": 0}, {"rows": "2"}, {"maxlength": -1}, {"flex": True}, {"flex": "2"}]
    )
    def test_bad_layout_values_are_refused(self, hint):
        with pytest.raises(ConfigError, match="positive number"):
            _parse(_form([_details(_text("title", **hint))]))

    def test_flex_may_be_a_decimal(self):
        parts = _parse(_form([_details(_text("title", flex=1.5))]))
        assert parts.layout == {"title": {"flex": 1.5}}


# ---------------------------------------------------------------------------
# Checks against the database
# ---------------------------------------------------------------------------

class TestDatabaseChecks:
    def test_view_must_match_the_one_the_app_wires(self, tmp_path):
        with pytest.raises(ConfigError, match="app wires"):
            _load(tmp_path, _form([_details(_text("title"))], view="test.v_other"))

    def test_control_must_be_a_column_of_the_view(self, tmp_path):
        with pytest.raises(FieldSchemaError, match="nosuch"):
            _load(tmp_path, _form([_details(_text("title"), _text("nosuch"))]))

    def test_all_missing_columns_are_named_together(self, tmp_path):
        with pytest.raises(FieldSchemaError, match="aaa, bbb"):
            _load(tmp_path, _form([_details(_text("aaa"), _text("bbb"))]))

    def test_select_options_are_loaded_once_per_source(self, tmp_path):
        kinds = [{"value": 1, "label": "One"}]
        kit = _load(
            tmp_path,
            _form([_details(
                {"name": "kind_id", "type": "select", "label": "Kind", "source": "kinds"},
            )]),
            lookups={"kinds": kinds},
        )
        assert kit.options == {"kinds": kinds}

    def test_unresolved_source_stops_startup(self, tmp_path):
        with pytest.raises(FieldSchemaError, match="kinds"):
            _load(
                tmp_path,
                _form([_details(
                    {"name": "kind_id", "type": "select", "label": "Kind", "source": "kinds"},
                )]),
                lookups={},
            )

    def test_columns_the_form_leaves_out_are_allowed(self, tmp_path):
        kit = _load(tmp_path, _form([_details(_text("title"))]))
        assert [field.name for field in kit.fields] == ["title"]

    def test_built_kit_groups_lines_and_tabs_like_fieldkit(self, tmp_path):
        kit = _load(tmp_path, _form([
            _details(_text("title", row="a"), _text("kind_id", row="a")),
            {"id": "body", "label": "Body", "controls": [
                {"name": "body", "type": "textarea", "label": "Body"}
            ]},
        ]))
        assert [[field.name for field in line] for line in kit.field_rows] == [
            ["title", "kind_id"]
        ]
        assert [pane["slug"] for pane in kit.tab_panes] == ["body"]
