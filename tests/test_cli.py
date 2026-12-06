"""Hardware-free tests for how the CLI starts keystroke reactions."""
import sys
from argparse import Namespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f87pro import cli
from f87pro.themes import BrightnessAdjusted, get_theme


class _FailingListener:
    def __init__(self, on_key_led):
        self.failure = "no Input Monitoring permission"

    def start(self):
        return False


def test_reactive_run_reports_a_listener_that_cannot_start(monkeypatch):
    # Returning None (not False) lets a reactive-by-default theme fall back
    # to playing without keystrokes instead of exiting.
    monkeypatch.setattr(cli, "MacOSKeyListener", _FailingListener)
    outcome = cli._run_reactive_theme(object(), get_theme("halo"), Namespace(duration=None))
    assert outcome is None


def test_brightness_wrapper_keeps_reactive_defaults():
    wrapped = BrightnessAdjusted(get_theme("halo"), 0.5)
    assert wrapped.reactive_by_default
    assert wrapped.reactive_bubble_colors == get_theme("halo").reactive_bubble_colors
