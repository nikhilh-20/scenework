import pytest

from bookpractice import config, templates
from bookpractice.errors import BookError


def test_placeholders_are_filled(tmp_path):
    (tmp_path / "t.md").write_text("Turn {turn} of {limit}", encoding="utf-8")
    assert templates.render("t.md", {"turn": 2, "limit": 10}, tmp_path) == "Turn 2 of 10"


def test_braces_inside_a_value_are_left_alone(tmp_path):
    (tmp_path / "t.md").write_text("Brief: {brief}", encoding="utf-8")
    assert templates.render("t.md", {"brief": '{"a":"{x}"}'}, tmp_path) == 'Brief: {"a":"{x}"}'


def test_a_missing_file_is_an_error(tmp_path):
    with pytest.raises(BookError, match="template is missing: nope.md"):
        templates.render("nope.md", {}, tmp_path)


def test_a_placeholder_without_a_value_is_an_error(tmp_path):
    (tmp_path / "t.md").write_text("Hello {name}", encoding="utf-8")
    with pytest.raises(BookError, match="could not be filled: t.md"):
        templates.render("t.md", {}, tmp_path)


def test_a_stray_brace_is_an_error(tmp_path):
    (tmp_path / "t.md").write_text("Hello {", encoding="utf-8")
    with pytest.raises(BookError, match="could not be filled"):
        templates.render("t.md", {}, tmp_path)


def test_the_real_templates_fill_with_the_values_the_hooks_give():
    brief = templates.render(config.PARTNER_TURN_TEMPLATE, {"brief_json": "{}", "turn": 1})
    assert "Turn 1." in brief and "{" not in brief.replace("{}", "")
    assert templates.render(config.USER_STOPPED_TEMPLATE, {})
    over = templates.render(config.SCENE_OVER_TEMPLATE, {"end_reason": "deal", "scene_id": "s1"})
    assert "s1" in over and "deal" in over
