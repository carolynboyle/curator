"""
tests.unit.test_formkit_actions - FormActions.from_yaml and the group label.

The detail panel's footer buttons are boxed under a heading ("Search actions")
built from the preset's group_label pattern and the entity's form-file title.
"""

from pathlib import Path

import yaml

from curator.formkit import FormActions

_SHIPPED_FORMS = Path(__file__).parents[2] / "src" / "curator" / "data" / "forms.yaml"


def _forms(tmp_path, preset: dict) -> Path:
    path = tmp_path / "forms.yaml"
    config = {
        "buttons": {"save": {"label": "Save", "type": "submit", "class": "btn-save"}},
        "presets": {"panel": {"actions": [{"button": "save"}], **preset}},
    }
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return path


class TestGroupLabel:
    def test_title_fills_the_pattern(self, tmp_path):
        path = _forms(tmp_path, {"group_label": "{title} actions"})

        assert FormActions.from_yaml(path, "panel", title="Search")["group_label"] == (
            "Search actions"
        )

    def test_untitled_wording_when_there_is_no_title(self, tmp_path):
        path = _forms(
            tmp_path, {"group_label": "{title} actions", "group_label_untitled": "Actions"}
        )

        assert FormActions.from_yaml(path, "panel")["group_label"] == "Actions"

    def test_no_label_when_the_preset_names_none(self, tmp_path):
        path = _forms(tmp_path, {})

        assert FormActions.from_yaml(path, "panel", title="Search")["group_label"] == ""

    def test_shipped_detail_panel_preset_labels_the_group(self):
        loaded = FormActions.from_yaml(_SHIPPED_FORMS, "detail_panel", title="Search")

        assert loaded["group_label"] == "Search actions"
        assert FormActions.from_yaml(_SHIPPED_FORMS, "detail_panel")["group_label"] == "Actions"

    def test_buttons_are_unchanged(self, tmp_path):
        path = _forms(tmp_path, {"group_label": "{title} actions"})

        loaded = FormActions.from_yaml(path, "panel", title="Search")

        assert [action["label"] for action in loaded["actions"]] == ["Save"]
