"""Tests for overriding theme settings from the command line."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f87pro import cli
from f87pro.themes import THEMES, get_theme


def test_settings_expose_constants_with_their_defaults():
    settings = get_theme("blaze").settings()
    assert settings["kick-reach"] == 0.15
    assert settings["reactive-by-default"] is False
    # How sound is heard lives on the tracker, under the audio- prefix.
    assert settings["audio-beat-ratio"] == 1.45
    # Protocol facts and palettes are not settings.
    assert "audio-window" not in settings
    assert "ramp" not in get_theme("waterfall").settings()


def test_overrides_change_only_what_was_named_and_not_the_registry():
    theme = cli._build_theme("blaze", 100, cli.parse_setting_overrides(
        ["kick_reach=0.4", "audio-beat-ratio=1.1", "--seed=3"]))
    settings = theme.settings()
    assert settings["kick-reach"] == 0.4
    assert settings["audio-beat-ratio"] == 1.1
    assert settings["seed"] == 3
    assert settings["churn"] == get_theme("blaze").settings()["churn"]
    assert get_theme("blaze").settings()["kick-reach"] == 0.15


def test_tracker_overrides_survive_a_restart():
    theme = cli._build_theme("pulse", 100, {"audio-beat-ratio": "2"})
    theme._restart()
    assert theme.settings()["audio-beat-ratio"] == 2.0


def test_theme_audio_constant_is_not_routed_to_the_tracker():
    theme = cli._build_theme("pulse", 100, {"audio-stall-seconds": "1"})
    assert theme.settings()["audio-stall-seconds"] == 1.0


def test_boolean_and_optional_settings_parse():
    theme = cli._build_theme("flow", 100, {
        "reactive-by-default": "yes", "reactive-base-brightness": "0.6"})
    assert theme.reactive_by_default is True
    assert theme.reactive_base_brightness == 0.6


@pytest.mark.parametrize("overrides, message", [
    ({"nope": "1"}, "Unknown setting"),
    ({"seed": "1.5"}, "whole number"),
    ({"kick-reach": "big"}, "takes a number"),
    ({"audio-beat-ratio": "x"}, "takes a number"),
    ({"reactive-by-default": "maybe"}, "true or false"),
])
def test_bad_overrides_are_rejected(overrides, message):
    with pytest.raises(ValueError, match=message):
        cli._build_theme("blaze", 100, overrides)


def test_set_needs_a_name_and_a_value():
    with pytest.raises(ValueError, match="NAME=VALUE"):
        cli.parse_setting_overrides(["seed"])


def test_every_theme_lists_and_accepts_its_own_settings():
    for name, theme in THEMES.items():
        settings = theme.settings()
        assert settings, name
        echoed = {key: str(value) for key, value in settings.items() if value is not None}
        cli._build_theme(name, 100, echoed).color_at(0, 0, 0.1)
