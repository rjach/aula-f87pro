"""
Command-line overrides for the numbers that shape a theme.

Every theme keeps its tuning as class constants (`_KICK_DECAY_TIME = 0.14`)
plus a few public behaviour attributes (`reactive_surge`). Rather than
declaring each one again for the CLI, the constants themselves are the
settings: `_KICK_DECAY_TIME` is exposed as `kick-decay-time`, and an override
is an instance attribute that shadows the class default. Untouched settings
keep their defaults, so a theme's look only changes where the user asks.
"""
import re
from typing import Dict, Iterable, Mapping, Union

Scalar = Union[int, float, bool]

#: Constant-style names (`_BEAT_RATIO`, `SILENCE_LEVEL`) are the tunables.
_CONSTANT_NAME = re.compile(r"^_?[A-Z][A-Z0-9_]*$")

#: Public behaviour attributes that are tunable too. These may default to
#: None ("use the shared default"), in which case they take a number.
PUBLIC_SETTINGS = (
    "frames_per_second",
    "reactive_base_brightness",
    "reactive_bubble_lifetime",
    "reactive_bubble_radius",
    "reactive_surge",
    "reactive_by_default",
)

_TRUE_WORDS = {"1", "true", "yes", "on"}
_FALSE_WORDS = {"0", "false", "no", "off"}


def setting_name(attribute: str) -> str:
    """`_KICK_DECAY_TIME` -> `kick-decay-time`."""
    return attribute.lstrip("_").lower().replace("_", "-")


def normalize_setting_name(name: str) -> str:
    """Accept `--Kick_Decay_Time` and friends as `kick-decay-time`."""
    return name.strip().lstrip("-").lower().replace("_", "-")


def _is_tunable(attribute: str, value: object) -> bool:
    if attribute in PUBLIC_SETTINGS:
        return True
    # Palettes, tuples and other structured constants are not settable from
    # a single command-line value.
    return bool(_CONSTANT_NAME.match(attribute)) and isinstance(value, (int, float))


def setting_attributes(target: object, fixed: Iterable[str] = ()) -> Dict[str, str]:
    """
    Map each tunable setting of `target` to the attribute that stores it.

    @param target - The object whose class constants are the settings.
    @param fixed - Attribute names to leave out, e.g. protocol facts that
        would break the maths if changed.
    @returns Setting name -> attribute name, base classes first.
    """
    excluded = set(fixed)
    found: Dict[str, str] = {}
    for klass in reversed(type(target).__mro__):
        for attribute, value in vars(klass).items():
            if attribute not in excluded and _is_tunable(attribute, value):
                found[setting_name(attribute)] = attribute
    return found


def current_settings(target: object, fixed: Iterable[str] = ()) -> Dict[str, object]:
    """
    @param target - The object to inspect.
    @param fixed - Attribute names to leave out.
    @returns Setting name -> its current value, sorted by name.
    """
    attributes = setting_attributes(target, fixed)
    return {name: getattr(target, attributes[name]) for name in sorted(attributes)}


def parse_setting_value(name: str, raw: str, default: object) -> Scalar:
    """
    Convert a command-line value to the type of the setting's default.

    @param name - Setting name, for the error message.
    @param raw - The value as typed.
    @param default - The current value; its type decides the parsing. None
        (an unset optional number) parses as a float.
    @returns The parsed value.
    @raises ValueError If `raw` is not a valid value of that type.
    """
    text = raw.strip()
    if isinstance(default, bool):
        lowered = text.lower()
        if lowered in _TRUE_WORDS:
            return True
        if lowered in _FALSE_WORDS:
            return False
        raise ValueError(f"Setting '{name}' takes true or false, got '{raw}'")
    try:
        if isinstance(default, int):
            return int(text)
        return float(text)
    except ValueError:
        kind = "a whole number" if isinstance(default, int) else "a number"
        raise ValueError(f"Setting '{name}' takes {kind}, got '{raw}'") from None


def apply_settings(target: object, overrides: Mapping[str, str], owner: str,
                   fixed: Iterable[str] = ()) -> None:
    """
    Set each override as an instance attribute shadowing the class default.

    Everything is validated before anything is set, so a typo never leaves
    the target half-configured.

    @param target - The object to configure.
    @param overrides - Setting name -> value as typed.
    @param owner - What the settings belong to, for error messages.
    @param fixed - Attribute names that may not be set.
    @raises ValueError On an unknown setting or an unparseable value.
    """
    attributes = setting_attributes(target, fixed)
    unknown = sorted(name for name in overrides if name not in attributes)
    if unknown:
        raise ValueError(
            f"Unknown setting(s) for {owner}: {', '.join(unknown)}. "
            f"List them with --params."
        )
    parsed = {
        attributes[name]: parse_setting_value(name, raw, getattr(target, attributes[name]))
        for name, raw in overrides.items()
    }
    for attribute, value in parsed.items():
        setattr(target, attribute, value)
