import argparse
import sys
import os
import time
import threading
from typing import Dict, List, Optional
from .device import AulaF87Pro
from .colors import parse_color_input, predefined_colors
from .pywal import load_wal_colors, WalFileWatcher
from .themes import THEMES, DEFAULT_THEME, BrightnessAdjusted, get_theme
from .audio import SystemAudioListener
from .reactive import BUBBLE_LIFETIME, BUBBLE_MAX_RADIUS, BubbleField, MacOSKeyListener
from .preview import preview as preview_theme
from .layout import KEY_POSITIONS
from .tuning import normalize_setting_name

#: --duration is shared by several effects, but themes should run until
#: interrupted while the older colour effects keep their historic 10s default.
DEFAULT_EFFECT_DURATION = 10.0
DEFAULT_THEME_DURATION = 0.0
FULL_BRIGHTNESS_PERCENT = 100
#: A --preview with no explicit duration runs long enough to judge the theme.
PREVIEW_DURATION = 8.0
#: Longest wait for the audio helper to deliver sound or fail (it fails fast
#: on a missing permission) before the lights start, so a failure is printed
#: where it can be read rather than under the animation.
AUDIO_SETTLE_SECONDS = 2.0
#: Bubbles are short and fast, so they need a higher frame rate than a drifting
#: background theme does.
REACTIVE_FPS = 60
#: The moving base is dimmed hard so the warm bubbles read clearly against it.
#: At full brightness the cool gradient competes with the highlight.
REACTIVE_BASE_BRIGHTNESS = 0.40

def create_parser():
    parser = argparse.ArgumentParser(
        description="Control the Aula F87 Pro RGB keyboard",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  aula-f87pro --color red
  aula-f87pro --color "#FF0000"
  aula-f87pro --color "255,0,0"
  aula-f87pro --breathing blue --duration 30
  aula-f87pro --theme aurora       # animated aurora theme (runs until Ctrl+C)
  aula-f87pro --theme dusk --brightness 60
  aula-f87pro --theme aurora --reactive  # flowing base + bubble on each keystroke
  aula-f87pro --theme sandfall --reactive  # every keystroke drops a grain of sand
  aula-f87pro --theme pulse        # lights dance to whatever the Mac is playing
  aula-f87pro --theme tide --preview   # preview in the terminal, no hardware
  aula-f87pro --theme blaze --params   # list blaze's settings and defaults
  aula-f87pro --theme blaze --set audio-beat-ratio=1.2 --set kick-reach=0.3
  aula-f87pro --list-themes
  aula-f87pro --pywal              # accent color from pywal
  aula-f87pro --pywal gradient     # gradient with pywal colors
  aula-f87pro --test
  aula-f87pro --off
  aula-f87pro --find-interface
        """
    )

     # Device connection options
    parser.add_argument('--find-interface', action='store_true',
                        help='Find and save the working RGB interface')
    parser.add_argument('--force-find', action='store_true',
                        help='Force re-detection of interface (ignore saved)')
    parser.add_argument('--show-config', action='store_true',
                        help='Show current saved configuration')
    
    # Color commands
    parser.add_argument('--color', type=str,
                        help='Set solid color (hex: #FF0000, RGB: 255,0,0, or name: red)')
    parser.add_argument('--breathing', nargs='?', const='__pywal__', default=None,
                        help='Breathing effect with color (same formats as --color). Color optional if --pywal is used.')
    parser.add_argument('--duration', type=float, default=None,
                        help='Effect duration in seconds; 0 runs until Ctrl+C '
                             '(default: 10 for --color/--breathing, 0 for --theme)')

    # Animated themes
    parser.add_argument('--theme', nargs='?', const=DEFAULT_THEME, default=None,
                        choices=sorted(THEMES),
                        help=f'Play an animated per-key theme (default: {DEFAULT_THEME})')
    parser.add_argument('--reactive', action='store_true',
                        help='Dim the theme into a moving backdrop and raise a 3D '
                             'bubble wherever a key is pressed (macOS)')
    parser.add_argument('--list-themes', action='store_true',
                        help='List available themes')
    parser.add_argument('--preview', action='store_true',
                        help='Render the theme in the terminal instead of on the keyboard')
    parser.add_argument('--set', action='append', default=[], dest='settings',
                        metavar='NAME=VALUE',
                        help='Override one of the theme\'s settings; repeatable. '
                             'Anything not set keeps its default (see --params)')
    parser.add_argument('--params', action='store_true',
                        help='List the theme\'s settings and their defaults')
    parser.add_argument('--brightness', type=int, default=FULL_BRIGHTNESS_PERCENT,
                        metavar='1-100',
                        help='Theme brightness percentage (default: 100)')
    
    # Pywal integration
    parser.add_argument('--pywal', nargs='?', const='solid', default=None,
                        choices=['solid', 'gradient'],
                        help='Use pywal colors (solid=accent, gradient=row colors)')
    parser.add_argument('--watch', action='store_true',
                        help='Watch for changes in pywal colors and update automatically')

    # Utility commands
    parser.add_argument('--test', action='store_true',
                        help='Run RGB test sequence')
    parser.add_argument('--off', action='store_true',
                        help='Turn off all lighting')
    parser.add_argument('--list-colors', action='store_true',
                        help='List available predefined colors')
    
    return parser

def _resolve_duration(args, fallback: float) -> float:
    """
    Pick the effect duration, honouring an explicit --duration.

    @param args - Parsed CLI arguments.
    @param fallback - Duration to use when --duration was not passed.
    @returns The duration in seconds.
    """
    return fallback if args.duration is None else args.duration


def parse_setting_overrides(pairs: List[str]) -> Dict[str, str]:
    """
    Turn repeated `--set NAME=VALUE` arguments into a mapping.

    @param pairs - The raw `NAME=VALUE` strings, in order; later ones win.
    @returns Normalized setting name -> value as typed.
    @raises ValueError If a pair has no '=' or no name.
    """
    overrides: Dict[str, str] = {}
    for pair in pairs:
        name, separator, value = pair.partition("=")
        name = normalize_setting_name(name)
        if not separator or not name:
            raise ValueError(f"--set expects NAME=VALUE, got '{pair}'")
        overrides[name] = value
    return overrides


def _build_theme(theme_name: str, brightness_percent: int,
                 overrides: Optional[Dict[str, str]] = None):
    """
    Resolve a theme by name, apply setting overrides and brightness.

    @param theme_name - Name of a registered theme.
    @param brightness_percent - Brightness from 1 to 100.
    @param overrides - Setting name -> value; unnamed settings keep defaults.
    @returns The theme, wrapped for brightness when it is not already full.
    @raises ValueError If the brightness is outside the valid range, or a
        setting is unknown or has an invalid value.
    """
    if not 1 <= brightness_percent <= FULL_BRIGHTNESS_PERCENT:
        raise ValueError(
            f"Brightness must be between 1 and {FULL_BRIGHTNESS_PERCENT}, "
            f"got {brightness_percent}"
        )

    # A fresh instance, so overrides never leak into the shared registry.
    theme = type(get_theme(theme_name))()
    if overrides:
        theme.configure(overrides)
    if brightness_percent == FULL_BRIGHTNESS_PERCENT:
        return theme
    return BrightnessAdjusted(theme, brightness_percent / FULL_BRIGHTNESS_PERCENT)


def _start_audio_listener(theme):
    """
    Feed system audio to a theme that wants it.

    Capture failing is never fatal: the theme falls back to its own idle show,
    so the user gets lights either way and a hint on how to enable sound.

    @param theme - The theme about to play.
    @returns The running listener, or None when the theme ignores audio or
        capture could not start.
    """
    if not theme.listens_to_audio:
        return None

    settled = threading.Event()

    def report_failure(reason):
        print(f"System audio unavailable: {reason}\nPlaying the idle show instead.")

    def on_late_failure(reason):
        # Failures before settling are reported below, synchronously.
        if settled.is_set():
            report_failure(reason)

    listener = SystemAudioListener(on_levels=theme.on_audio_levels, on_failure=on_late_failure)
    if not listener.start() or not listener.wait_until_settled(AUDIO_SETTLE_SECONDS):
        report_failure(listener.failure)
        return None
    settled.set()
    print("Listening to system audio (levels only; nothing is recorded).")
    return listener


def _run_reactive_theme(keyboard, theme, args) -> Optional[bool]:
    """
    Play a theme with keystroke bubbles, feeding presses to the theme too.

    @param keyboard - The connected keyboard.
    @param theme - The theme to play underneath the bubbles.
    @param args - Parsed CLI arguments (for the duration).
    @returns Whether playback ended cleanly, or None when the key listener
        could not start (the reason has been printed).
    """
    base_brightness = theme.reactive_base_brightness
    if base_brightness is None:
        base_brightness = REACTIVE_BASE_BRIGHTNESS
    base = BrightnessAdjusted(theme, base_brightness)
    field = BubbleField(
        lifetime=theme.reactive_bubble_lifetime or BUBBLE_LIFETIME,
        max_radius=theme.reactive_bubble_radius or BUBBLE_MAX_RADIUS,
        colors=theme.reactive_bubble_colors,
    )

    def on_key_led(led):
        field.trigger(led)
        position = KEY_POSITIONS.get(led)
        if position is not None:
            theme.on_key_press(*position)

    listener = MacOSKeyListener(on_key_led=on_key_led)
    if not listener.start():
        print(f"Error: {listener.failure}")
        return None

    print("Listening for keystrokes (key positions only; nothing is recorded).")
    try:
        return keyboard.run_reactive(
            base, field,
            duration=_resolve_duration(args, DEFAULT_THEME_DURATION),
            frames_per_second=REACTIVE_FPS,
        )
    finally:
        listener.stop()


def _print_settings(theme) -> None:
    """List a theme's settings with their defaults, ready to copy into --set."""
    settings = theme.settings()
    width = max(len(name) for name in settings)
    print(f"Settings for {theme.name} (override with --set NAME=VALUE):")
    for name in sorted(settings):
        value = settings[name]
        shown = "default" if value is None else value
        print(f"  {name:<{width}}  {shown}")


def main():
    parser = create_parser()
    args = parser.parse_args()
    keyboard = AulaF87Pro()
    
    if args.list_colors:
        print("Available predefined colors:")
        colors = predefined_colors()
        for name, rgb in colors.items():
            print(f"  {name:<10} RGB{rgb}")
        return 0
    
    
    if args.list_themes:
        print("Available themes:")
        for theme_name in sorted(THEMES):
            print(f"  {theme_name:<10} {THEMES[theme_name].description}")
        print(f"\nDefault: {DEFAULT_THEME}")
        print("Preview one without hardware:  aula-f87pro --theme aurora --preview")
        return 0

    if args.show_config:
        keyboard.config_manager.show_config()
        return 0
    
    if args.find_interface:
        path = keyboard.find_working_interface()
        if path:
            print(f"\nWorking interface found and saved!")
            print("You can now use other commands.")
        else:
            print("No working interface found.")
            return 1
        return 0
    
    if args.params:
        theme_name = args.theme or DEFAULT_THEME
        _print_settings(get_theme(theme_name))
        return 0

    if args.settings and not args.theme:
        print("Error: --set needs --theme")
        return 1

    if args.theme:
        try:
            selected_theme = _build_theme(
                args.theme, args.brightness, parse_setting_overrides(args.settings))
        except ValueError as error:
            print(f"Error: {error}")
            return 1

        if args.preview:
            audio_listener = _start_audio_listener(selected_theme)
            try:
                preview_theme(
                    selected_theme,
                    duration=_resolve_duration(args, DEFAULT_THEME_DURATION) or PREVIEW_DURATION,
                )
            finally:
                if audio_listener:
                    audio_listener.stop()
            return 0

    if not keyboard.connect(force_find=args.force_find):
        print("\nFailed to connect to keyboard.")
        print("Once access is granted, try --find-interface to confirm the RGB interface.")
        if args.theme:
            print(f"Meanwhile you can preview the theme: "
                  f"aula-f87pro --theme {args.theme} --preview")
        return 1

    audio_listener = _start_audio_listener(selected_theme) if args.theme else None
    try:
        if args.off:
            print("Turning off all lighting...")
            if keyboard.turn_off():
                print("Lighting turned off.")
            else:
                print("Failed to turn off lighting.")
                return 1
        
        elif args.test:
            keyboard.test_sequence()
            print("Test sequence completed.")
        
        elif args.color:
            try:
                r, g, b = parse_color_input(args.color)
                print(f"Setting solid color: RGB({r}, {g}, {b})")
                if keyboard.set_solid_color(r, g, b, _resolve_duration(args, DEFAULT_EFFECT_DURATION)):
                    print("Color set successfully.")
                else:
                    print("Failed to set color.")
                    return 1
            except ValueError as e:
                print(f"Error parsing color: {e}")
                return 1
        
        elif args.theme and (args.reactive or selected_theme.reactive_by_default):
            outcome = _run_reactive_theme(keyboard, selected_theme, args)
            if outcome is None and args.reactive:
                return 1
            if outcome is None:
                # The theme only asked for keystrokes by default, so a missing
                # Input Monitoring permission shouldn't stop the lights.
                print("Playing without keystroke reactions.")
                outcome = keyboard.run_theme(
                    selected_theme, _resolve_duration(args, DEFAULT_THEME_DURATION))
            if not outcome:
                return 1

        elif args.theme:
            if not keyboard.run_theme(
                selected_theme, _resolve_duration(args, DEFAULT_THEME_DURATION)
            ):
                return 1

        elif args.breathing or args.pywal:
            # State for watch mode - uses threading.Event for signaling
            change_event = threading.Event()
            stop_flag = threading.Event()
            
            # Callback for the file watcher
            def on_colors_changed():
                print("Pywal colors changed. Reloading...")
                change_event.set()
            
            # Start watcher if in watch mode
            watcher = None
            if args.watch:
                watcher = WalFileWatcher(on_change=on_colors_changed, debounce_seconds=1.0)
                watcher.start()
                print("Watching for pywal changes using inotify...")
            
            # Callback for effects to check if they should stop
            def should_stop_check():
                return change_event.is_set() or stop_flag.is_set()

            try:
                while True:
                    change_event.clear()
                    
                    # Load colors if potentially needed
                    colors = None
                    if args.pywal or (args.breathing == '__pywal__'):
                        colors = load_wal_colors()
                        if not colors and args.watch:
                            # If file disappears or is empty, wait and retry
                            time.sleep(1)
                            continue
                        elif not colors:
                            print("Error: Could not load pywal colors.")
                            return 1

                    # --- Breathing Logic ---
                    if args.breathing:
                        r, g, b = 0, 0, 0
                        base_data = None
                        if args.breathing == '__pywal__':
                            if args.pywal == 'gradient':
                                base_data = keyboard.create_gradient_data(colors)
                            else:
                                if len(colors) > 1: r, g, b = colors[1]
                                elif len(colors) > 0: r, g, b = colors[0]
                        else:
                            try:
                                r, g, b = parse_color_input(args.breathing)
                            except: pass 

                        if base_data:
                            print(f"Starting {'watched ' if args.watch else ''}breathing effect (Gradient)...")
                            keyboard.breathing_effect(0, 0, 0, _resolve_duration(args, DEFAULT_EFFECT_DURATION) if not args.watch else 0, base_rgb_data=base_data, should_stop=should_stop_check)
                        else:
                            print(f"Starting {'watched ' if args.watch else ''}breathing effect RGB({r},{g},{b})...")
                            keyboard.breathing_effect(r, g, b, _resolve_duration(args, DEFAULT_EFFECT_DURATION) if not args.watch else 0, should_stop=should_stop_check)

                    # --- Static Pywal Logic (if not breathing) ---
                    elif args.pywal:
                        if args.pywal == 'gradient':
                            print(f"Starting {'watched ' if args.watch else ''}pywal gradient...")
                            keyboard.set_pywal_gradient(colors, _resolve_duration(args, DEFAULT_EFFECT_DURATION) if not args.watch else 0, should_stop=should_stop_check)
                        else:
                            # Solid accent
                            if len(colors) > 1: r, g, b = colors[1]
                            elif len(colors) > 0: r, g, b = colors[0]
                            else: r,g,b = 255,255,255
                            
                            print(f"Starting {'watched ' if args.watch else ''}pywal solid RGB({r},{g},{b})...")
                            keyboard.set_solid_color(r, g, b, _resolve_duration(args, DEFAULT_EFFECT_DURATION) if not args.watch else 0, should_stop=should_stop_check)
                    
                    # If not watching, or we stopped for a reason other than file change, exit
                    if not args.watch or not change_event.is_set():
                        break
                    
            finally:
                if watcher:
                    watcher.stop()

        else:
            print("No command specified. Use --help for available options.")
            return 1
    
    except KeyboardInterrupt:
        print("\nOperation interrupted.")
    except Exception as e:
        print(f"Unexpected error: {e}")
        return 1
    finally:
        if audio_listener:
            audio_listener.stop()
        keyboard.disconnect()
    
    return 0

if __name__ == "__main__":
    sys.exit(main())