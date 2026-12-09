"""
tests.unit.test_link_grid - curator.link_grid and the shipped link_grid_tabs.

The loader checks each tab definition, so one bad entry in curator.yaml
skips that tab with a warning instead of breaking a panel.
"""

import copy
import logging
from pathlib import Path

import yaml

from curator.link_grid import link_grid_tabs_for

CONFIG = yaml.safe_load(
    (Path(__file__).parents[2] / "src" / "curator" / "data" / "curator.yaml")
    .read_text(encoding="utf-8")
)


def _tab(**overrides):
    tab = {
        "id": "things", "label": "Things", "noun": "thing", "parent_key": "owner_id",
        "link_key": "thing_id", "list_url": "/t/{parent_id}", "save_new_url": "/t/save",
        "save_url": "/t/{id}/save", "delete_url": "/t/{id}", "picker_url": "/things",
        "picker_id_field": "id", "picker_fields": ["name"], "linked_id_field": "thing_pk",
        "columns": [{"field": "name", "title": "Name"}, {"field": "notes", "title": "Note"}],
        "note_field": "notes",
    }
    tab.update(overrides)
    return tab


def _load(*tabs):
    return link_grid_tabs_for("owners", {"owners": list(tabs)})


class TestShippedDefinitions:
    def test_searches_ship_a_records_tab(self):
        tabs = link_grid_tabs_for("searches", CONFIG["link_grid_tabs"])

        assert [t["id"] for t in tabs] == ["records"]

    def test_records_ship_a_found_by_tab_that_cannot_link(self):
        tabs = link_grid_tabs_for("records", CONFIG["link_grid_tabs"])

        assert [t["id"] for t in tabs] == ["found_by"]
        assert tabs[0]["can_link"] is False
        assert tabs[0]["open_id_field"] == "search_pk"

    def test_found_by_shows_searched_at_as_a_date(self):
        tab = link_grid_tabs_for("records", CONFIG["link_grid_tabs"])[0]
        columns = {c["field"]: c for c in tab["columns"]}

        assert columns["searched_at"]["format"] == "date"

    def test_other_entities_get_none(self):
        assert link_grid_tabs_for("projects", CONFIG["link_grid_tabs"]) == []

    def test_records_tab_picks_by_internal_id_and_hides_linked_records(self):
        tab = link_grid_tabs_for("searches", CONFIG["link_grid_tabs"])[0]

        assert tab["picker_id_field"] == "id"
        assert tab["linked_id_field"] == "record_pk"
        assert tab["open_id_field"] == "record_pk"

    def test_the_note_is_a_real_column(self):
        tab = link_grid_tabs_for("searches", CONFIG["link_grid_tabs"])[0]

        assert tab["note_field"] in [c["field"] for c in tab["columns"]]

    def test_no_missing_entity_section_is_fine(self):
        assert link_grid_tabs_for("searches", None) == []
        assert link_grid_tabs_for("searches", {}) == []


class TestValidation:
    def test_a_good_tab_is_returned_unchanged(self):
        assert _load(_tab()) == [_tab()]

    def test_the_input_config_is_not_modified(self):
        config = {"owners": [_tab()]}
        before = copy.deepcopy(config)

        link_grid_tabs_for("owners", config)

        assert config == before

    def test_missing_required_key_skips_the_tab_with_a_warning(self, caplog):
        tab = _tab()
        del tab["picker_url"]

        with caplog.at_level(logging.WARNING):
            assert _load(tab) == []

        assert "picker_url" in caplog.text

    def test_a_tab_that_cannot_link_needs_no_picker(self):
        tab = _tab(can_link=False)
        for key in ("picker_url", "picker_fields", "delete_url", "save_new_url"):
            del tab[key]

        assert _load(tab) == [tab]

    def test_one_bad_tab_does_not_hide_the_good_one(self):
        bad = _tab(id="bad", columns=[])

        assert [t["id"] for t in _load(bad, _tab())] == ["things"]

    def test_duplicate_id_keeps_the_first(self):
        first, second = _tab(label="First"), _tab(label="Second")

        tabs = _load(first, second)

        assert [t["label"] for t in tabs] == ["First"]

    def test_column_without_a_title_is_rejected(self):
        assert _load(_tab(columns=[{"field": "name"}])) == []

    def test_duplicate_column_fields_are_rejected(self):
        columns = [{"field": "name", "title": "A"}, {"field": "name", "title": "B"}]

        assert _load(_tab(columns=columns)) == []

    def test_note_field_must_be_a_column(self):
        assert _load(_tab(note_field="missing")) == []

    def test_note_field_is_optional(self):
        tab = _tab()
        del tab["note_field"]

        assert [t["id"] for t in _load(tab)] == ["things"]

    def test_picker_fields_must_be_a_list(self):
        assert _load(_tab(picker_fields="name")) == []

    def test_open_entity_needs_an_open_id_field(self):
        assert _load(_tab(open_entity="things")) == []
        assert _load(_tab(open_entity="things", open_id_field="thing_pk")) != []

    def test_a_tab_that_is_not_a_mapping_is_skipped(self):
        assert link_grid_tabs_for("owners", {"owners": ["nonsense", _tab()]})[0]["id"] == "things"
