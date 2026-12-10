# Changelog
All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]
### Added
- Theme settings: every theme's tuning numbers (and, on sound themes, how
  sound is heard: `audio-beat-ratio`, `audio-level-curve`, ...) can be
  overridden with `--set NAME=VALUE`, keeping defaults for the rest.
  `--params` lists a theme's settings. `useKeyTheme` passes any other
  `--name=value` through as a setting and remembers them with the theme.
- `halo`, a neon sound-reactive theme: a glowing spectrum with a white-hot
  crest, a halo ring and a board-wide thump on every beat, colours that step
  round a cyan-to-magenta wheel, and treble glints. Each keypress flashes the
  key and throws its own halo. It plays a beat of its own in silence.
- `Theme.reactive_by_default`: a theme can react to keystrokes without
  `--reactive`, and still plays if the key listener can't start.
- `Theme.reactive_bubble_colors` sets the colours of keystroke bubbles.

### Changed
- `matrix` now reacts to the Mac's sound: each column follows the band
  under it, so loud bands fall faster with longer, brighter trails, bass
  lifts the green glow, and beats drop bursts of fresh streaks. In silence
  it keeps its original code rain.
- `voltage` now reacts to the Mac's sound: one arc per part of the
  spectrum (bass, mids, treble) lit by its band, loudness speeds the arcs,
  treble drives the crackle, bass charges the field, and beats strike
  lightning. In silence it keeps its original sweeping arcs.

### Added
- Four more sound-reactive themes: `blaze` (fire where bass lifts the
  flames and beats throw sparks), `waterfall` (a scrolling spectrogram),
  `monsoon` (treble rain and beat ripples on dark water) and `core` (a
  reactor core on a spinning colour wheel; every band flares out in its own
  direction, and any hit in the mix, not just the kick, flashes the board
  and fires coloured shockwaves).
- `sound.AudioTheme`, the shared base for sound themes: it owns the audio
  queue, the spectrum tracker and the idle-to-music hand-over.
- `pulse` theme: an equalizer driven by the Mac's sound output, captured
  through a small ScreenCaptureKit helper (`audio_tap.swift`). Bars adjust to
  the track's volume, bass beats send rings and shift the colours, and with
  no sound it plays a rainbow equalizer show with a heartbeat.
- `Theme.listens_to_audio` and `Theme.on_audio_levels(levels)` hooks, fed by
  `audio.SystemAudioListener`.
- `forge` theme: a simulation where each keypress strikes the metal, heating
  that key and throwing sparks. Steady typing builds momentum that heats the
  whole board to white-hot. Left idle, it plays a fire show of its own.
- `sandfall` theme: falling-sand physics where each keypress drops a grain from
  that key. It's the first simulation theme (`SimulationTheme` in
  `simulation.py`), where the board keeps state and keypresses feed into it.
- `Theme.on_key_press(row, column)` hook, called under `--reactive`.

### Changed
- `pulse` now builds on `AudioTheme`; it behaves the same as before.
- The fire palette and spark physics from `forge` are now shared helpers
  (`FIRE_RAMP`, `move_sparks`, `add_spark_light`) in `simulation.py`.
- The theme contract and colour helpers moved to `theme_base.py`. `themes.py`
  re-exports them, so existing imports still work.

## [0.1.0] - 2025-05-31
### Added
- Initial release of `aula-f87pro-cli`.
- Basic functionality to set solid color, turn off lights, and run breathing effect.
- Device connection and interface finding logic.
- Configuration management for saving device path.
- CLI argument parsing for different modes.