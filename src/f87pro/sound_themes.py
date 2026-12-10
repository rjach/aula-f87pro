"""
More sound-reactive themes, built on `sound.AudioTheme`.

Each one reads the same tracked spectrum as `pulse` but draws it as a
different picture: fire, a scrolling spectrogram, rain, a reactor core,
electric arcs and neon halos.
All of them drive one scene from inputs blended by `presence`, so the idle
show and the music are the same world and the hand-over has no seam.
"""
import math
import random
from typing import List

from .layout import BOARD_WIDTH_UNITS, KEY_POSITIONS, PIXEL_COLUMNS, physical_x
from .simulation import FIRE_RAMP, _mix, _Spark, add_spark_light, move_sparks
from .sound import (
    BASS_BANDS,
    MID_BANDS,
    TREBLE_BANDS,
    AudioTheme,
    _add_light,
    _hue_color,
    _ring_light,
    _Wave,
)
from .theme_base import (
    KEYBOARD_COLUMNS,
    KEYBOARD_ROWS,
    _FULL_TURN,
    _lerp,
    RGB,
    _stable_jitter,
    hex_to_rgb,
    sample_palette,
    sample_ramp,
    scale_brightness,
)

_WHITE: RGB = (255, 255, 255)
_BOTTOM_ROW = KEYBOARD_ROWS - 1


def _height(row: int) -> float:
    """0.0 on the bottom row, 1.0 on the function row."""
    return (_BOTTOM_ROW - row) / _BOTTOM_ROW


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


# --------------------------------------------------------------------------
# blaze
# --------------------------------------------------------------------------

class BlazeTheme(AudioTheme):
    """
    A fire that burns to the music.

    Bass sets how high the flames climb, with each column also following the
    band under it (bass in the middle, treble at the edges), so the fire has
    the shape of the song. Every beat throws a burst of sparks up from the
    bottom row and kicks the flames higher for a moment, and treble crackles
    along the flame tips.

    In silence it smoulders: low flames in the same reds and oranges, with
    the odd spark, never a cold colour. Under --reactive each key press
    flares the key you hit and throws a couple of sparks.
    """

    name = "blaze"
    description = "Fire that burns to your Mac's sound: bass lifts the flames, beats throw sparks"

    #: How high the flames reach (0-1 of the board) while idle, and sway.
    _IDLE_REACH = 0.45
    _IDLE_SWAY = 0.10
    #: Flame reach with music: never below the floor, up to floor + range.
    _MUSIC_REACH_FLOOR = 0.15
    _MUSIC_REACH_RANGE = 0.8
    #: Share of a column's reach set by the overall bass; the rest follows
    #: the band under that column.
    _BASS_SHARE = 0.55
    #: A beat lifts every flame by this much, decaying over `_KICK_DECAY_TIME`.
    _KICK_REACH = 0.15
    _KICK_DECAY_TIME = 0.14

    #: Heat lost per unit of height: a flame reaching the top row has its
    #: tip at ~0.1 heat, so only the bed goes white-hot.
    _HEAT_FALLOFF = 0.9
    #: Drifting glow above the flames, so the upper rows smoulder rather
    #: than sit at one flat coal colour.
    _EMBER_GLOW = 0.07
    _EMBER_DRIFT = 1.3
    _CHURN = 0.14
    _RISE_SPEED = 3.0
    #: Treble flicker at the flame tips, and the small flicker idle keeps.
    _CRACKLE = 0.45
    _IDLE_CRACKLE = 0.12
    _CRACKLE_SPEED = 23.0
    _TIP_WIDTH = 0.3

    _BEAT_SPARKS = 6
    _IDLE_SPARK_INTERVAL = 0.8
    _IDLE_SPARKS = 2
    _PRESS_SPARKS = 2
    _SPARK_GRAVITY = 12.0
    _SPARK_RADIUS = 0.55
    _MAX_SPARKS = 48

    _FLARE_HEAT = 0.8
    _FLARE_LIFETIME = 0.5
    _FLARE_RADIUS = 1.1
    _MAX_FLARES = 16

    _MIN_BRIGHTNESS = 0.9
    _SEED = 451

    def _reset_scene(self) -> None:
        self._random = random.Random(self._SEED)
        self._sparks: List[_Spark] = []
        self._flares: List[_Wave] = []
        self._kick = 0.0
        self._next_idle_spark = 0.0

    def _apply_press(self, row: int, column: int) -> None:
        key_x = physical_x(row, column)
        if len(self._flares) >= self._MAX_FLARES:
            self._flares.pop(0)
        self._flares.append(_Wave(key_x, row, 1.0, 0.0))
        self._throw_sparks(key_x, row, self._PRESS_SPARKS)

    def _step_scene(self, now: float, dt: float) -> None:
        if self._tracker.take_beat():
            self._kick = 1.0
            for _ in range(self._BEAT_SPARKS):
                self._throw_sparks(self._random.uniform(1.0, BOARD_WIDTH_UNITS - 1.0),
                                   _BOTTOM_ROW, 1)
        # Idle sparks thin out as the music takes over and beats supply them.
        if now >= self._next_idle_spark:
            self._next_idle_spark = now + self._IDLE_SPARK_INTERVAL
            if self._random.random() > self.presence:
                self._throw_sparks(self._random.uniform(2.0, BOARD_WIDTH_UNITS - 2.0),
                                   _BOTTOM_ROW, self._IDLE_SPARKS)

        self._kick *= math.exp(-dt / self._KICK_DECAY_TIME)
        self._sparks = move_sparks(self._sparks, dt, self._SPARK_GRAVITY)
        for flare in self._flares:
            flare.age += dt
        self._flares = [flare for flare in self._flares if flare.age < self._FLARE_LIFETIME]

    def _throw_sparks(self, x: float, row: float, count: int) -> None:
        for _ in range(count):
            if len(self._sparks) >= self._MAX_SPARKS:
                self._sparks.pop(0)
            self._sparks.append(_Spark(
                x=x,
                y=float(row),
                velocity_x=self._random.uniform(-3.0, 3.0),
                velocity_y=-self._random.uniform(8.0, 13.0),
                lifetime=self._random.uniform(0.5, 0.9),
            ))

    def _render_key(self, row: int, column: int, elapsed: float) -> RGB:
        key_x = physical_x(row, column)
        height = _height(row)
        reach = self._reach(key_x, elapsed)

        churn = (
            math.sin(key_x * 0.9 - elapsed * self._RISE_SPEED + row * 1.3)
            + math.sin(key_x * 0.41 + elapsed * 1.7)
        ) * 0.5
        heat = reach - height * self._HEAT_FALLOFF + self._CHURN * churn
        embers = self._EMBER_GLOW * (1.0 + math.sin(key_x * 0.7 + row * 2.1 + elapsed * self._EMBER_DRIFT))
        heat = max(heat, embers)

        crackle_strength = self._with_music(self._IDLE_CRACKLE,
                                            self._CRACKLE * self._band_mean(TREBLE_BANDS))
        near_tip = max(0.0, 1.0 - abs(height - reach) / self._TIP_WIDTH)
        flicker = math.sin(elapsed * self._CRACKLE_SPEED + _stable_jitter(row, column) * 40.0)
        heat += crackle_strength * near_tip * flicker

        for flare in self._flares:
            distance = math.hypot(key_x - flare.x, row - flare.row)
            fade = 1.0 - flare.age / self._FLARE_LIFETIME
            heat += self._FLARE_HEAT * fade * math.exp(-(distance / self._FLARE_RADIUS) ** 2)

        heat = _clamp(heat)
        color = sample_ramp(FIRE_RAMP, heat)
        color = scale_brightness(color, self._MIN_BRIGHTNESS + (1.0 - self._MIN_BRIGHTNESS) * heat)
        return add_spark_light(color, self._sparks, key_x, row, self._SPARK_RADIUS)

    def _reach(self, key_x: float, elapsed: float) -> float:
        """How high the flame above this column climbs, 0-1 of the board."""
        idle = self._IDLE_REACH + self._IDLE_SWAY * math.sin(elapsed * 0.7 + key_x * 0.35)
        spread = min(1.0, abs(key_x / BOARD_WIDTH_UNITS - 0.5) * 2)
        drive = (self._BASS_SHARE * self._band_mean(BASS_BANDS)
                 + (1.0 - self._BASS_SHARE) * self._band_at(spread))
        music = self._MUSIC_REACH_FLOOR + self._MUSIC_REACH_RANGE * drive
        return self._with_music(idle, music) + self._KICK_REACH * self._kick


# --------------------------------------------------------------------------
# waterfall
# --------------------------------------------------------------------------

class WaterfallTheme(AudioTheme):
    """
    A scrolling spectrogram: the last moments of the song, left to right.

    Each row is a slice of the spectrum, bass on the bottom row and treble on
    the function row. The right edge is the sound right now, and every column
    slides left as time passes, so a melody climbing the scale reads as a
    diagonal and a drop reads as a wall of light sweeping across the board.
    Beats are stamped into the column that heard them and travel with it.

    In silence it scrolls a slow made-up song of its own, with a soft beat.
    """

    name = "waterfall"
    description = "Scrolling spectrogram of your Mac's sound: bass at the bottom, now on the right"

    #: Seconds between columns. 18 columns of this is ~1.6 s of history.
    _SCROLL_INTERVAL = 0.09
    _BANDS_PER_ROW = 2

    #: Deep violet through magenta to hot pink, quietest first.
    _RAMP = [
        hex_to_rgb("#3a0a6e"),
        hex_to_rgb("#7a17c9"),
        hex_to_rgb("#d21fbf"),
        hex_to_rgb("#ff3d8b"),
        hex_to_rgb("#ffb3d9"),
    ]
    _MIN_BRIGHTNESS = 0.45
    _BEAT_WHITENING = 0.55

    _IDLE_BEAT_PERIOD = 1.8
    _IDLE_BEAT_STRENGTH = 0.5

    def _reset_scene(self) -> None:
        self._history: List[List[float]] = [[0.0] * KEYBOARD_ROWS for _ in range(PIXEL_COLUMNS)]
        self._history_beats: List[float] = [0.0] * PIXEL_COLUMNS
        self._live: List[float] = [0.0] * KEYBOARD_ROWS
        self._live_beat = 0.0
        self._since_push = 0.0
        self._next_idle_beat = self._IDLE_BEAT_PERIOD

    def _apply_press(self, row: int, column: int) -> None:
        # A key press lights the column under that key, which then scrolls
        # left from where you hit it like any other sound.
        index = self._column_under(physical_x(row, column))
        if index >= PIXEL_COLUMNS:
            self._live[row] = 1.0
        else:
            self._history[index][row] = 1.0

    def _step_scene(self, now: float, dt: float) -> None:
        heard = [self._with_music(self._idle_level(row, now), self._row_level(row))
                 for row in range(KEYBOARD_ROWS)]
        # Keep the loudest moment since the last push, so short transients
        # still make it into the history rather than falling between columns.
        self._live = [max(live, level) for live, level in zip(self._live, heard)]

        if self._tracker.take_beat():
            self._live_beat = 1.0
        if now >= self._next_idle_beat:
            self._next_idle_beat = now + self._IDLE_BEAT_PERIOD
            self._live_beat = max(self._live_beat, self._IDLE_BEAT_STRENGTH * (1.0 - self.presence))

        self._since_push += dt
        if self._since_push >= self._SCROLL_INTERVAL:
            self._since_push -= self._SCROLL_INTERVAL
            self._history = self._history[1:] + [self._live]
            self._history_beats = self._history_beats[1:] + [self._live_beat]
            self._live = heard
            self._live_beat = 0.0

    def _row_level(self, row: int) -> float:
        first = (_BOTTOM_ROW - row) * self._BANDS_PER_ROW
        return self._band_mean(range(first, first + self._BANDS_PER_ROW))

    @staticmethod
    def _idle_level(row: int, now: float) -> float:
        return _clamp(0.42 + 0.28 * math.sin(now * 1.1 + row * 0.9)
                      + 0.18 * math.sin(now * 2.7 - row * 1.9 + 1.0))

    def _render_key(self, row: int, column: int, elapsed: float) -> RGB:
        # Column i is centred at i + 0.5 - phase, so content glides left
        # between pushes. Index PIXEL_COLUMNS is the live, still-filling one.
        position = self._position_under(physical_x(row, column))
        lower = int(position)
        upper = min(lower + 1, PIXEL_COLUMNS)
        blend = position - lower

        level = self._column_level(lower, row) * (1 - blend) + self._column_level(upper, row) * blend
        beat = self._column_beat(lower) * (1 - blend) + self._column_beat(upper) * blend

        color = scale_brightness(sample_ramp(self._RAMP, level),
                                 self._MIN_BRIGHTNESS + (1.0 - self._MIN_BRIGHTNESS) * level)
        return _mix(color, _WHITE, beat * self._BEAT_WHITENING * (0.4 + 0.6 * level))

    def _position_under(self, key_x: float) -> float:
        """Fractional history index shown at `key_x`; PIXEL_COLUMNS is live."""
        phase = self._since_push / self._SCROLL_INTERVAL
        return max(0.0, min(float(PIXEL_COLUMNS), key_x - 0.5 + phase))

    def _column_under(self, key_x: float) -> int:
        return round(self._position_under(key_x))

    def _column_level(self, index: int, row: int) -> float:
        return self._live[row] if index >= PIXEL_COLUMNS else self._history[index][row]

    def _column_beat(self, index: int) -> float:
        return self._live_beat if index >= PIXEL_COLUMNS else self._history_beats[index]


# --------------------------------------------------------------------------
# monsoon
# --------------------------------------------------------------------------

class _Drop:
    """A raindrop landing on a key and rippling outward."""

    __slots__ = ("x", "row", "age", "strength", "speed", "lifetime", "width")

    def __init__(self, x: float, row: float, strength: float, speed: float,
                 lifetime: float, width: float):
        self.x = x
        self.row = row
        self.age = 0.0
        self.strength = strength
        self.speed = speed
        self.lifetime = lifetime
        self.width = width


class MonsoonTheme(AudioTheme):
    """
    The music as rain on dark water.

    Treble sets how hard it rains: hi-hats and cymbals land as small drops on
    random keys, each rippling outward. Every beat drops one big drop whose
    rings spread across the board and run through the small ones. Bass
    swells a glow up from the bottom rows, like the sea lifting.

    In silence it drizzles over a slow swell, in the same blues.
    """

    name = "monsoon"
    description = "Rain on dark water: treble falls as drops, beats send big ripples, bass swells"

    _WATER = [
        hex_to_rgb("#041b3d"),  # deep water, still clearly lit
        hex_to_rgb("#073f80"),
        hex_to_rgb("#0b74bd"),
        hex_to_rgb("#1cc4e8"),
    ]
    _DROP_TINT = hex_to_rgb("#c4f4ff")

    _BASE_GLOW = 0.12
    #: Swell height at full bass, falling off upward over `_SWELL_DEPTH` rows.
    _SWELL = 0.75
    _SWELL_DEPTH = 1.7
    _IDLE_SWELL = 0.28
    _IDLE_SWELL_SWAY = 0.14
    _MIN_BRIGHTNESS = 0.6

    #: Drops per second: idle drizzle, and with music a floor plus treble.
    _IDLE_RAIN = 3.0
    _MUSIC_RAIN_FLOOR = 2.0
    _MUSIC_RAIN_RANGE = 22.0

    _SMALL_DROP = dict(strength=0.6, speed=5.0, lifetime=0.55, width=0.55)
    _BIG_DROP = dict(strength=1.0, speed=9.0, lifetime=1.0, width=0.9)
    _PRESS_DROP = dict(strength=0.8, speed=6.0, lifetime=0.7, width=0.6)
    #: The splash at the centre of a fresh drop fades this fast.
    _SPLASH_FADE_RATE = 6.0
    _MAX_DROPS = 28
    _SEED = 1984

    def _reset_scene(self) -> None:
        self._random = random.Random(self._SEED)
        self._drops: List[_Drop] = []
        self._rain_owed = 0.0

    def _apply_press(self, row: int, column: int) -> None:
        self._add_drop(physical_x(row, column), row, self._PRESS_DROP)

    def _step_scene(self, now: float, dt: float) -> None:
        if self._tracker.take_beat():
            self._add_drop(self._random.uniform(3.0, BOARD_WIDTH_UNITS - 3.0),
                           self._random.uniform(1.0, _BOTTOM_ROW - 1.0), self._BIG_DROP)

        music_rain = self._MUSIC_RAIN_FLOOR + self._MUSIC_RAIN_RANGE * self._band_mean(TREBLE_BANDS)
        self._rain_owed += self._with_music(self._IDLE_RAIN, music_rain) * dt
        while self._rain_owed >= 1.0:
            self._rain_owed -= 1.0
            self._add_drop(self._random.uniform(0.0, BOARD_WIDTH_UNITS),
                           self._random.randint(0, _BOTTOM_ROW), self._SMALL_DROP)

        for drop in self._drops:
            drop.age += dt
        self._drops = [drop for drop in self._drops if drop.age < drop.lifetime]

    def _add_drop(self, x: float, row: float, kind: dict) -> None:
        if len(self._drops) >= self._MAX_DROPS:
            self._drops.pop(0)
        self._drops.append(_Drop(x, row, **kind))

    def _render_key(self, row: int, column: int, elapsed: float) -> RGB:
        key_x = physical_x(row, column)
        idle_swell = self._IDLE_SWELL + self._IDLE_SWELL_SWAY * math.sin(elapsed * 0.6 + key_x * 0.3)
        swell = self._with_music(idle_swell, self._SWELL * self._band_mean(BASS_BANDS))
        glow = self._BASE_GLOW + swell * math.exp(-(_BOTTOM_ROW - row) / self._SWELL_DEPTH)

        glow = _clamp(glow)
        color = scale_brightness(sample_ramp(self._WATER, glow),
                                 self._MIN_BRIGHTNESS + (1.0 - self._MIN_BRIGHTNESS) * glow)

        for drop in self._drops:
            fade = (1.0 - drop.age / drop.lifetime) ** 1.5
            ring = _ring_light(key_x, row, drop.x, drop.row, drop.age * drop.speed, drop.width)
            distance_sq = (key_x - drop.x) ** 2 + (row - drop.row) ** 2
            splash = math.exp(-distance_sq / 0.5) * max(0.0, 1.0 - drop.age * self._SPLASH_FADE_RATE)
            amount = (ring * fade + splash) * drop.strength
            if amount > 0.02:
                color = _add_light(color, self._DROP_TINT, amount)
        return color


# --------------------------------------------------------------------------
# core
# --------------------------------------------------------------------------

class CoreTheme(AudioTheme):
    """
    A reactor core in the middle of the board, in every colour at once.

    The whole spectrum is drawn in circles. Bass sets the size of the
    white-hot core, and around it every band of the song flares out in its
    own direction: bass straight down toward the spacebar, mids out to the
    sides, treble up to the function row, mirrored left and right. Each
    direction reaches as far as its band is loud, so vocals, synths and hats
    all move the picture, not just the kick.

    Any sudden rise anywhere in the spectrum (a kick, a snare, a clap, a
    vocal entry) flashes the board and punches the core, and the biggest
    hits fire a shockwave. Bass beats also turn the colour wheel a step.
    Loudness heats the reactor within a second or so, which spins the wheel
    faster, brightens the board and burns the core whiter.

    In silence the core breathes, a phantom spectrum sways around it, and a
    shockwave goes out every few seconds.
    """

    name = "core"
    description = "Reactor core whose flares follow the whole spectrum; every hit flashes and fires shockwaves"

    _CENTER_X = BOARD_WIDTH_UNITS / 2
    _CENTER_ROW = _BOTTOM_ROW / 2
    #: Rows count this much more than key widths, so the core is a wide oval
    #: that fills the board's shape instead of a circle lost in the middle.
    _ROW_STRETCH = 1.6
    _MAX_RADIUS = math.hypot(BOARD_WIDTH_UNITS / 2, (_BOTTOM_ROW / 2) * _ROW_STRETCH)

    # Colour. Hues are fractions of the colour wheel.
    #: Hue turns once round the core: a full rainbow in every frame. The
    #: wheel wraps, so the seam behind the centre is invisible.
    _HUE_AROUND = 1.0
    #: Extra hue from the core out to the rim, bending the wheel into a swirl.
    _HUE_OUTWARD = 0.3
    #: Offsets from the wheel under them, so flares and shockwaves never
    #: share the backdrop's colour.
    _FLARE_HUE_OFFSET = 0.33
    _SHOCK_HUE_OFFSET = 0.5
    _BEAT_HUE_STEP = 0.09
    #: Wheel turns per second, idle and with the reactor fully hot.
    _IDLE_SPIN = 0.04
    _HOT_SPIN = 0.3

    #: Brightness of the wheel behind everything, cool and hot. Kept well
    #: lit so every key shows its colour, not just the lit shapes.
    _BACKDROP_COOL = 0.35
    _BACKDROP_HOT = 0.5
    _BACKDROP_SATURATION = 0.9
    #: How white the centre of the core burns, cool and hot.
    _CORE_WHITEN_COOL = 0.35
    _CORE_WHITEN_HOT = 0.85

    # Shape, all in 0-1 of the distance from the centre to the corner.
    _CORE_MIN = 0.08
    _CORE_RANGE = 0.25
    _CORE_EDGE = 0.1

    #: Flares are measured to the board's edge in their own direction (1.0),
    #: so a loud treble band reaches the top row as surely as the mids reach
    #: the sides. A full band overshoots a little so it can touch the edge.
    _FLARE_REACH = 1.15
    _FLARE_EDGE = 0.18
    _FLARE_STRENGTH = 0.9
    _FLARE_TIP_WHITENING = 0.45
    _FLARE_TIP_WIDTH = 0.12
    #: Below 1.0 lifts quiet bands, so soft parts of a mix still flare out.
    _FLARE_CURVE = 0.6

    #: A "hit" is the summed rise of every band since the last step, so a
    #: snare or a vocal entry counts as much as a kick.
    _HIT_GAIN = 4.0
    _HIT_DECAY_TIME = 0.12
    _HIT_BACKDROP = 0.35
    _HIT_CORE = 0.12
    #: A hit this strong (after gain) fires a shockwave of its own.
    _HIT_SHOCK_THRESHOLD = 0.6
    _HIT_SHOCK_REFRACTORY = 0.15

    _KICK_CORE = 0.08
    _KICK_DECAY_TIME = 0.15
    _SHOCK_SPEED = 2.4              # radii per second
    _SHOCK_WIDTH = 0.07
    _SHOCK_LIFETIME = 0.55
    _SHOCK_STRENGTH = 0.85
    _SHOCK_SATURATION = 0.6
    _MAX_SHOCKS = 8

    #: Seconds for the reactor's temperature to follow loudness. Short, so
    #: a drop or a breakdown shows within a beat or two.
    _HEAT_TIME = 0.8
    _IDLE_TEMPERATURE = 0.15
    _IDLE_SHOCK_PERIOD = 3.2

    _PRESS_FLASH_LIFETIME = 0.35
    _PRESS_SATURATION = 0.35
    _MAX_PRESS_FLASHES = 12

    def _reset_scene(self) -> None:
        #: Shockwaves as waves from the centre; `hue_shift` holds the hue
        #: each was fired in, so it keeps its colour as the wheel turns.
        self._shocks: List[_Wave] = []
        self._presses: List[_Wave] = []
        self._kick = 0.0
        self._hit = 0.0
        self._since_hit_shock = math.inf
        self._previous_levels = list(self._levels)
        self._temperature = self._IDLE_TEMPERATURE
        self._hue = 0.0
        self._next_idle_shock = self._IDLE_SHOCK_PERIOD

    def _apply_press(self, row: int, column: int) -> None:
        if len(self._presses) >= self._MAX_PRESS_FLASHES:
            self._presses.pop(0)
        self._presses.append(_Wave(physical_x(row, column), row, 1.0, self._hue))

    def _step_scene(self, now: float, dt: float) -> None:
        if self._tracker.take_beat():
            self._hue += self._BEAT_HUE_STEP
            self._fire_shock()
        self._track_hits(dt)
        if now >= self._next_idle_shock:
            self._next_idle_shock = now + self._IDLE_SHOCK_PERIOD
            if self.presence < 0.5:
                self._fire_shock()

        target = self._with_music(self._IDLE_TEMPERATURE, self._tracker.loudness)
        self._temperature += (target - self._temperature) * (1.0 - math.exp(-dt / self._HEAT_TIME))
        self._hue += (self._IDLE_SPIN + self._HOT_SPIN * self._temperature) * dt
        self._kick *= math.exp(-dt / self._KICK_DECAY_TIME)

        for wave in self._shocks + self._presses:
            wave.age += dt
        self._shocks = [shock for shock in self._shocks if shock.age < self._SHOCK_LIFETIME]
        self._presses = [press for press in self._presses if press.age < self._PRESS_FLASH_LIFETIME]

    def _track_hits(self, dt: float) -> None:
        """Turn a sudden rise anywhere in the spectrum into a flash."""
        rise = sum(max(0.0, level - previous)
                   for level, previous in zip(self._levels, self._previous_levels))
        self._previous_levels = list(self._levels)
        hit = min(1.0, rise / len(self._levels) * self._HIT_GAIN) * self.presence

        self._hit = max(hit, self._hit * math.exp(-dt / self._HIT_DECAY_TIME))
        self._since_hit_shock += dt
        if hit >= self._HIT_SHOCK_THRESHOLD and self._since_hit_shock >= self._HIT_SHOCK_REFRACTORY:
            self._since_hit_shock = 0.0
            self._fire_shock()

    def _fire_shock(self) -> None:
        self._kick = 1.0
        if len(self._shocks) >= self._MAX_SHOCKS:
            self._shocks.pop(0)
        self._shocks.append(_Wave(self._CENTER_X, self._CENTER_ROW, self._SHOCK_STRENGTH,
                                  self._hue + self._SHOCK_HUE_OFFSET))

    def _render_key(self, row: int, column: int, elapsed: float) -> RGB:
        key_x = physical_x(row, column)
        across = key_x - self._CENTER_X
        down = (row - self._CENTER_ROW) * self._ROW_STRETCH
        radius = math.hypot(across, down) / self._MAX_RADIUS
        angle = math.atan2(down, across) / (2 * math.pi)
        wheel = self._hue + angle * self._HUE_AROUND + radius * self._HUE_OUTWARD
        heat = self._temperature

        backdrop = self._BACKDROP_COOL + (self._BACKDROP_HOT - self._BACKDROP_COOL) * heat
        backdrop = min(1.0, backdrop + self._HIT_BACKDROP * self._hit)
        color = scale_brightness(_hue_color(wheel, self._BACKDROP_SATURATION), backdrop)

        color = self._add_flare(color, wheel, key_x, row, elapsed)
        color = _add_light(color, self._core_color(wheel, radius), self._core_light(radius, elapsed))

        for shock in self._shocks:
            offset = (radius - shock.age * self._SHOCK_SPEED) / self._SHOCK_WIDTH
            amount = shock.strength * math.exp(-offset * offset) * (1.0 - shock.age / self._SHOCK_LIFETIME)
            if amount > 0.02:
                color = _add_light(color, _hue_color(shock.hue_shift + angle, self._SHOCK_SATURATION), amount)
        for press in self._presses:
            distance = math.hypot(key_x - press.x, row - press.row)
            amount = math.exp(-distance * distance) * (1.0 - press.age / self._PRESS_FLASH_LIFETIME)
            if amount > 0.02:
                color = _add_light(color, _hue_color(wheel + 0.5, self._PRESS_SATURATION), amount)
        return color

    def _core_light(self, radius: float, elapsed: float) -> float:
        """How lit the core is at `radius`, 0-1: bass and every hit size it."""
        bass = self._with_music(0.35 + 0.25 * math.sin(elapsed * 1.5), self._band_mean(BASS_BANDS))
        core_size = (self._CORE_MIN + self._CORE_RANGE * bass
                     + self._KICK_CORE * self._kick + self._HIT_CORE * self._hit)
        outside = max(0.0, radius - core_size) / self._CORE_EDGE
        return math.exp(-outside * outside)

    def _add_flare(self, color: RGB, wheel: float, key_x: float, row: int, elapsed: float) -> RGB:
        """
        Light the key under the flare for its direction's band: bass straight
        down, mids to the sides, treble straight up, mirrored left and right.
        """
        across = (key_x - self._CENTER_X) / (BOARD_WIDTH_UNITS / 2)
        down = (row - self._CENTER_ROW) / (_BOTTOM_ROW / 2)
        reach_used = math.hypot(across, down)
        spectrum = math.atan2(abs(across), down) / math.pi

        phantom = (0.45 + 0.2 * math.sin(elapsed * 1.1 + spectrum * 5.0)
                   + 0.12 * math.sin(elapsed * 2.7 - spectrum * 11.0))
        level = self._with_music(phantom, self._band_at(spectrum) ** self._FLARE_CURVE)
        reach = level * self._FLARE_REACH

        fill = _clamp((reach - reach_used) / self._FLARE_EDGE + 0.5)
        if fill <= 0.0:
            return color
        flare = _hue_color(wheel + self._FLARE_HUE_OFFSET)
        tip = math.exp(-((reach_used - reach) / self._FLARE_TIP_WIDTH) ** 2)
        flare = _mix(flare, _WHITE, tip * self._FLARE_TIP_WHITENING)
        return _add_light(color, flare, fill * self._FLARE_STRENGTH)

    def _core_color(self, wheel: float, radius: float) -> RGB:
        """The core takes the wheel's colour, burning whiter toward the centre."""
        whiten = self._CORE_WHITEN_COOL + (self._CORE_WHITEN_HOT - self._CORE_WHITEN_COOL) * self._temperature
        centre = math.exp(-(radius / max(self._CORE_MIN, 0.05)) ** 2)
        return _mix(_hue_color(wheel), _WHITE, whiten * (0.4 + 0.6 * centre))


# --------------------------------------------------------------------------
# voltage
# --------------------------------------------------------------------------

class _Strike:
    """A lightning bolt from the top row to the bottom, fading out."""

    __slots__ = ("column", "seed", "age", "strength")

    def __init__(self, column: float, seed: float, strength: float):
        self.column = column
        self.seed = seed
        self.age = 0.0
        self.strength = strength


class VoltageTheme(AudioTheme):
    """
    Electric arcs cracking across a dark blue field, charged by the music.

    Three jagged arcs sweep the board, one per part of the spectrum: bass,
    mids and treble. Each arc burns as bright and as thick as its band is
    loud, loudness drives them faster, and treble sets how hard they
    crackle. Bass charges the field itself, and every beat fires a lightning
    bolt top to bottom with a flash across the whole board.

    In silence the arcs keep sweeping at an even pace, as the original
    voltage theme did. Under --reactive each key press strikes the key.
    """

    name = "voltage"
    description = "Electric arcs charged by your Mac's sound: bands light the arcs, beats strike lightning"

    _FIELD = hex_to_rgb("#04122e")
    _ARC = hex_to_rgb("#7fdcff")
    _CORE = hex_to_rgb("#ffffff")

    #: One arc per band group, so every part of the mix moves the picture.
    _ARC_BANDS = (BASS_BANDS, MID_BANDS, TREBLE_BANDS)
    _ARC_SPEED = 1.9
    #: At full loudness the arcs sweep (1 + surge) times faster. Speed is
    #: integrated into a phase so a change in loudness never makes them jump.
    _SPEED_SURGE = 1.6
    _ARC_WIDTH = 0.62          # in key widths
    #: With music an arc's strength and width follow its band: never fully
    #: out, so the board keeps its shape in quiet passages.
    _MUSIC_ARC_FLOOR = 0.25
    _MUSIC_ARC_RANGE = 1.1
    _MUSIC_WIDTH_FLOOR = 0.6
    _MUSIC_WIDTH_RANGE = 0.9
    #: Lifts quiet bands, so soft parts of a mix still show.
    _ARC_CURVE = 0.7

    _CRACKLE_SPEED = 17.0
    #: Share of an arc's light the crackle can take away; 0.5 is the
    #: original voltage flicker.
    _IDLE_CRACKLE = 0.5
    _MUSIC_CRACKLE_FLOOR = 0.15
    _MUSIC_CRACKLE_RANGE = 0.6

    _GLOW = 0.30
    #: Bass lights the field toward the arc colour, so the board breathes.
    _FIELD_CHARGE = 0.35

    _STRIKE_WIDTH = 0.7
    _STRIKE_KINK = 1.6
    _STRIKE_LIFETIME = 0.3
    _BEAT_STRIKE = 1.0
    _PRESS_STRIKE = 0.8
    _MAX_STRIKES = 8
    _FLASH = 0.4
    _FLASH_DECAY_TIME = 0.1
    _SEED = 1879

    def _reset_scene(self) -> None:
        self._random = random.Random(self._SEED)
        self._phase = 0.0
        self._strikes: List[_Strike] = []
        self._flash = 0.0

    def _apply_press(self, row: int, column: int) -> None:
        self._add_strike(float(column), self._PRESS_STRIKE)

    def _step_scene(self, now: float, dt: float) -> None:
        if self._tracker.take_beat():
            self._flash = 1.0
            self._add_strike(self._random.uniform(1.0, KEYBOARD_COLUMNS - 2.0), self._BEAT_STRIKE)

        surge = self._with_music(0.0, self._SPEED_SURGE * self._tracker.loudness)
        self._phase += self._ARC_SPEED * (1.0 + surge) * dt
        self._flash *= math.exp(-dt / self._FLASH_DECAY_TIME)

        for strike in self._strikes:
            strike.age += dt
        self._strikes = [strike for strike in self._strikes if strike.age < self._STRIKE_LIFETIME]

    def _add_strike(self, column: float, strength: float) -> None:
        if len(self._strikes) >= self._MAX_STRIKES:
            self._strikes.pop(0)
        self._strikes.append(_Strike(column, self._random.uniform(0.0, _FULL_TURN), strength))

    def _arc_column(self, index: int, row: int) -> float:
        """Column this arc occupies at this row, zig-zagging as it descends."""
        phase = self._phase + index * 2.1
        sweep = (math.sin(phase) * 0.5 + 0.5) * (KEYBOARD_COLUMNS - 1)
        # The lateral kink per row is what makes it read as a jagged arc
        # rather than a straight moving line.
        kink = math.sin(row * 2.4 + phase * 2.7 + index) * 1.9
        return sweep + kink

    def _arc_light(self, row: int, column: int) -> float:
        intensity = 0.0
        for index, bands in enumerate(self._ARC_BANDS):
            level = self._band_mean(bands) ** self._ARC_CURVE
            strength = self._with_music(1.0, self._MUSIC_ARC_FLOOR + self._MUSIC_ARC_RANGE * level)
            width = self._ARC_WIDTH * self._with_music(
                1.0, self._MUSIC_WIDTH_FLOOR + self._MUSIC_WIDTH_RANGE * level)
            distance = abs(column - self._arc_column(index, row))
            intensity += strength * math.exp(-(distance * distance) / (2 * width * width))
        return intensity

    def _strike_light(self, row: int, column: int) -> float:
        light = 0.0
        for strike in self._strikes:
            bolt = strike.column + math.sin(row * 2.9 + strike.seed) * self._STRIKE_KINK
            distance = abs(column - bolt)
            fade = 1.0 - strike.age / self._STRIKE_LIFETIME
            light += strike.strength * fade * math.exp(
                -(distance * distance) / (2 * self._STRIKE_WIDTH ** 2))
        return light

    def _render_key(self, row: int, column: int, elapsed: float) -> RGB:
        crackle_depth = self._with_music(
            self._IDLE_CRACKLE,
            self._MUSIC_CRACKLE_FLOOR + self._MUSIC_CRACKLE_RANGE * self._band_mean(TREBLE_BANDS))
        # High-frequency crackle so the arcs flicker like real discharge.
        crackle = 1.0 - crackle_depth * (0.5 - 0.5 * math.sin(
            elapsed * self._CRACKLE_SPEED + _stable_jitter(row, column) * _FULL_TURN))
        intensity = self._arc_light(row, column) * crackle + self._strike_light(row, column)
        intensity = _clamp(intensity + self._FLASH * self._flash)

        charge = self._with_music(0.0, self._FIELD_CHARGE * self._band_mean(BASS_BANDS))
        field = tuple(int(_lerp(self._FIELD[i], self._ARC[i], charge)) for i in range(3))
        color = tuple(
            int(_lerp(field[i], self._ARC[i], min(1.0, intensity * 1.4)))
            for i in range(3)
        )
        if intensity > 0.75:
            core = (intensity - 0.75) / 0.25
            color = tuple(int(_lerp(color[i], self._CORE[i], core)) for i in range(3))

        return scale_brightness(color, self._GLOW + 0.7 + intensity * 0.3)


# --------------------------------------------------------------------------
# matrix
# --------------------------------------------------------------------------

class _Streak:
    """An extra drop of code rain falling once down one column."""

    __slots__ = ("column", "head", "speed")

    def __init__(self, column: int, head: float, speed: float):
        self.column = column
        self.head = head
        self.speed = speed


class MatrixTheme(AudioTheme):
    """
    Green code rain falling to the music.

    Every column is the band under it (bass in the middle, treble at the
    edges): a loud band makes its columns fall faster, with longer and
    brighter trails, so the rain takes the shape of the song. Bass lifts the
    green glow behind the rain, and every beat drops a burst of fresh
    streaks down the board with a green flash.

    In silence it is the original matrix rain. Under --reactive each key
    press drops a streak from the key you hit.
    """

    name = "matrix"
    description = "Green code rain falling to your Mac's sound: bands speed the rain, beats drop streaks"

    _HEAD = hex_to_rgb("#d9ffe6")
    _BRIGHT = hex_to_rgb("#31ff7a")
    _MID = hex_to_rgb("#0f9c3f")
    _FLOOR_COLOR = hex_to_rgb("#04160a")

    _FALL_SPEED = 5.2          # rows per second, before per-column variation
    #: Spread of per-column fall speeds. Without this every column shares one
    #: period and the whole board repeats exactly, which reads as a looping
    #: texture rather than rain.
    _SPEED_SPREAD = 0.55
    _TRAIL_LENGTH = 4.2        # rows
    _HEAD_LENGTH = 0.7         # rows counted as the bright head
    #: Cycle longer than the board so gaps appear between drops.
    _CYCLE = 13.0

    #: At full band level a column falls (1 + surge) times faster. Speed is
    #: integrated into each head's position so a change never makes it jump.
    _SPEED_SURGE = 1.8
    #: With music a column's trail length and brightness follow its band,
    #: never fully out, so quiet passages still read as rain.
    _MUSIC_TRAIL_FLOOR = 2.0
    _MUSIC_TRAIL_RANGE = 4.0
    _MUSIC_GLOW_FLOOR = 0.45
    _MUSIC_GLOW_RANGE = 0.75
    #: Lifts quiet bands, so soft parts of a mix still show.
    _BAND_CURVE = 0.7
    #: Bass lights the floor toward the trail green, so the board breathes.
    _FIELD_CHARGE = 0.3

    _BEAT_STREAKS = 4
    _STREAK_SPEED = 14.0
    _MAX_STREAKS = 24
    _FLASH = 0.25
    _FLASH_DECAY_TIME = 0.12
    _SEED = 1999

    def _reset_scene(self) -> None:
        self._random = random.Random(self._SEED)
        # Each column falls on its own offset and at its own speed, so the
        # rain is neither a solid bar nor a pattern that repeats as a whole.
        self._heads = [_stable_jitter(0, column) * self._CYCLE
                       for column in range(KEYBOARD_COLUMNS)]
        self._speeds = [
            self._FALL_SPEED * (1.0 + (_stable_jitter(1, column) - 0.5) * self._SPEED_SPREAD)
            for column in range(KEYBOARD_COLUMNS)
        ]
        self._streaks: List[_Streak] = []
        self._flash = 0.0

    def _apply_press(self, row: int, column: int) -> None:
        self._add_streak(column, float(row))

    def _step_scene(self, now: float, dt: float) -> None:
        if self._tracker.take_beat():
            self._flash = 1.0
            columns = self._random.sample(range(KEYBOARD_COLUMNS), self._BEAT_STREAKS)
            for column in columns:
                self._add_streak(column, 0.0)

        for column in range(KEYBOARD_COLUMNS):
            surge = self._with_music(0.0, self._SPEED_SURGE * self._column_level(column))
            self._heads[column] = (
                self._heads[column] + self._speeds[column] * (1.0 + surge) * dt
            ) % self._CYCLE
        self._flash *= math.exp(-dt / self._FLASH_DECAY_TIME)

        for streak in self._streaks:
            streak.head += streak.speed * dt
        self._streaks = [streak for streak in self._streaks
                         if streak.head - self._TRAIL_LENGTH <= _BOTTOM_ROW]

    def _add_streak(self, column: int, head: float) -> None:
        if len(self._streaks) >= self._MAX_STREAKS:
            self._streaks.pop(0)
        self._streaks.append(_Streak(column, head, self._STREAK_SPEED))

    def _column_level(self, column: int) -> float:
        """Level of the band under this column: bass in the middle, treble at the edges."""
        spread = abs(column / (KEYBOARD_COLUMNS - 1) - 0.5) * 2
        return self._band_at(spread) ** self._BAND_CURVE

    def _rain_color(self, behind: float, trail: float, glow: float) -> RGB:
        """Colour of a key `behind` rows above a falling head, black when outside the trail."""
        if behind < 0.0 or behind > trail:
            return (0, 0, 0)
        if behind <= self._HEAD_LENGTH:
            return self._HEAD
        decay = 1.0 - (behind - self._HEAD_LENGTH) / (trail - self._HEAD_LENGTH)
        base = tuple(int(_lerp(self._MID[i], self._BRIGHT[i], decay)) for i in range(3))
        return scale_brightness(base, (0.25 + decay * 0.75) * glow)

    def _render_key(self, row: int, column: int, elapsed: float) -> RGB:
        level = self._column_level(column)
        trail = self._with_music(self._TRAIL_LENGTH,
                                 self._MUSIC_TRAIL_FLOOR + self._MUSIC_TRAIL_RANGE * level)
        glow = self._with_music(1.0, self._MUSIC_GLOW_FLOOR + self._MUSIC_GLOW_RANGE * level)

        color = self._rain_color(self._heads[column] - row, trail, glow)
        for streak in self._streaks:
            if streak.column == column:
                lit = self._rain_color(streak.head - row, self._TRAIL_LENGTH, 1.0)
                color = tuple(max(color[i], lit[i]) for i in range(3))

        # Never fall below the resting glow, so no key looks dead.
        charge = self._with_music(0.0, self._FIELD_CHARGE * self._band_mean(BASS_BANDS))
        floor = tuple(int(_lerp(self._FLOOR_COLOR[i], self._MID[i], charge)) for i in range(3))
        color = tuple(max(floor[i], color[i]) for i in range(3))
        return _add_light(color, self._BRIGHT, self._FLASH * self._flash)


# --------------------------------------------------------------------------
# halo
# --------------------------------------------------------------------------

class _Sparkle:
    """A treble glint on one key, fading out."""

    __slots__ = ("row", "column", "age", "strength")

    def __init__(self, row: int, column: int, strength: float):
        self.row = row
        self.column = column
        self.age = 0.0
        self.strength = strength


class _Halo:
    """A ring racing out from a beat or a key press."""

    __slots__ = ("x", "row", "age", "strength", "hue_shift", "speed")

    def __init__(self, x: float, row: float, strength: float, hue_shift: float, speed: float):
        self.x = x
        self.row = row
        self.age = 0.0
        self.strength = strength
        self.hue_shift = hue_shift
        self.speed = speed


class HaloTheme(AudioTheme):
    """
    Neon light that jumps with the music and with your typing.

    Sound lifts a glowing spectrum up from the bottom row, mirrored like
    `pulse` (bass in the middle, treble at the edges), with a white-hot crest
    on top. Every beat fires a halo, a bright ring racing out from the
    middle of the board in the opposite colour, thumps the whole board
    brighter, and turns the colours a step round a cyan-blue-violet-magenta
    wheel. Treble glints across the keys and the mids set how hard the
    shimmer underneath ripples.

    It reacts to typing without --reactive: each key flashes white and
    throws its own halo, and fast typing pumps the glow and spins the
    colours. In silence it keeps playing at an easy tempo of its own.
    """

    name = "halo"
    description = "Neon spectrum with halo rings on every beat and keypress; reacts to typing by default"

    reactive_by_default = True
    reactive_bubble_lifetime = 0.3
    reactive_bubble_radius = 1.2
    reactive_bubble_colors = [hex_to_rgb(color) for color in ("#9ff6ff", "#c8b4ff", "#ffb4f0")]

    #: The colour wheel, sampled cyclically.
    _PALETTE = [hex_to_rgb(color) for color in
                ("#00eaff", "#1a7dff", "#4d3dff", "#a43cff", "#ff3dc8", "#7a3cff")]

    #: Seconds for a band to jump up to a louder level, and fall back.
    _RISE_TIME = 0.035
    _FALL_TIME = 0.2
    _LEVEL_CURVE = 0.75
    _GLOW_REACH = 1.12
    _GLOW_SOFTNESS = 0.22
    _CREST_WIDTH = 0.15
    _CREST_WHITENING = 0.6

    #: Brightness of an unlit key, and how far the glow and a beat lift it.
    #: The glow alone stops short of full so every beat has room to thump.
    _FLOOR = 0.14
    _BODY = 0.56
    _KICK_LIFT = 0.4
    _KICK_DECAY_TIME = 0.14

    _HUE_ACROSS = 0.3
    _HUE_DRIFT = 0.02           # turns per second
    _BEAT_HUE_STEP = 0.085
    _HUE_EASE_TIME = 0.2

    _SHIMMER_IDLE = 0.08
    _SHIMMER_MIDS = 0.3

    #: Beat halos: fast, bright rings out from the middle of the board.
    _HALO_SPEED = 15.0          # key widths per second
    _HALO_WIDTH = 0.95
    _HALO_LIFETIME = 0.75
    _HALO_ROW_STRETCH = 2.2     # draws the ring as an oval matching the board
    _BEAT_HALO = 1.0
    _PRESS_HALO = 0.75
    _PRESS_HALO_SPEED = 11.0
    _MAX_HALOS = 14

    _SPARKLE_RATE = 45.0        # glints per second at full treble
    _SPARKLE_LIFETIME = 0.35
    _MAX_SPARKLES = 40

    #: Keypress flash, and how much typing pumps the board.
    _PRESS_FLASH_TIME = 0.28
    _TYPING_PUMP = 0.18         # energy added per press
    _TYPING_DECAY_TIME = 0.8
    _TYPING_GLOW = 0.35         # extra glow height at full typing energy
    _TYPING_HUE_SPIN = 0.25     # extra turns per second at full energy

    # -- idle show ----------------------------------------------------------
    _IDLE_BEAT_PERIOD = 0.8
    _IDLE_SPARKLE_TREBLE = 0.25

    _CENTRE = (BOARD_WIDTH_UNITS / 2, 2.5)
    _SEED = 4242

    # ------------------------------------------------------------ world ---

    def _reset_scene(self) -> None:
        self._random = random.Random(self._SEED)
        self._soft = [0.0] * len(self._levels)
        self._hue = 0.0
        self._hue_target = 0.0
        self._kick = 0.0
        self._typing = 0.0
        self._halos: List[_Halo] = []
        self._sparkles: List[_Sparkle] = []
        self._flashes = {}
        self._idle_clock = 0.0
        self._key_cells = list(KEY_POSITIONS.values())

    def _apply_press(self, row: int, column: int) -> None:
        self._flashes[(row, column)] = 1.0
        self._typing = min(1.0, self._typing + self._TYPING_PUMP)
        self._hue_target += self._BEAT_HUE_STEP * 0.5
        # Each press's halo takes the next colour round, so a burst of typing
        # paints rings in several colours.
        shift = 0.33 + 0.17 * (len(self._halos) % 3)
        self._add_halo(_Halo(physical_x(row, column), row, self._PRESS_HALO, shift,
                             self._PRESS_HALO_SPEED))

    def _step_scene(self, now: float, dt: float) -> None:
        self._ease_levels(dt)

        if self._tracker.take_beat():
            self._beat(self._BEAT_HALO * (0.7 + 0.5 * self._band_mean(BASS_BANDS)))
        self._step_idle_tempo(dt)

        self._kick *= math.exp(-dt / self._KICK_DECAY_TIME)
        self._typing *= math.exp(-dt / self._TYPING_DECAY_TIME)
        self._hue_target += (self._HUE_DRIFT + self._TYPING_HUE_SPIN * self._typing) * dt
        self._hue += (self._hue_target - self._hue) * (1.0 - math.exp(-dt / self._HUE_EASE_TIME))

        self._age_effects(dt)
        self._spawn_sparkles(dt)

    def _beat(self, strength: float) -> None:
        self._kick = 1.0
        self._hue_target += self._BEAT_HUE_STEP
        centre_x, centre_row = self._CENTRE
        self._add_halo(_Halo(centre_x, centre_row, strength, 0.5, self._HALO_SPEED))

    def _step_idle_tempo(self, dt: float) -> None:
        """In silence, beats come from a steady tempo instead of the music."""
        if self.presence > 0.5:
            self._idle_clock = 0.0
            return
        self._idle_clock += dt
        if self._idle_clock >= self._IDLE_BEAT_PERIOD:
            self._idle_clock -= self._IDLE_BEAT_PERIOD
            self._beat(0.7 * (1.0 - self.presence))

    def _ease_levels(self, dt: float) -> None:
        for index, level in enumerate(self._levels):
            current = self._soft[index]
            time_constant = self._RISE_TIME if level > current else self._FALL_TIME
            self._soft[index] = current + (level - current) * (1.0 - math.exp(-dt / time_constant))

    def _add_halo(self, halo: _Halo) -> None:
        if len(self._halos) >= self._MAX_HALOS:
            self._halos.pop(0)
        self._halos.append(halo)

    def _age_effects(self, dt: float) -> None:
        for halo in self._halos:
            halo.age += dt
        self._halos = [halo for halo in self._halos if halo.age < self._HALO_LIFETIME]
        for sparkle in self._sparkles:
            sparkle.age += dt
        self._sparkles = [s for s in self._sparkles if s.age < self._SPARKLE_LIFETIME]
        fade = math.exp(-dt / self._PRESS_FLASH_TIME)
        self._flashes = {key: level * fade for key, level in self._flashes.items() if level > 0.03}

    def _spawn_sparkles(self, dt: float) -> None:
        treble = self._with_music(self._IDLE_SPARKLE_TREBLE, self._band_mean(TREBLE_BANDS))
        expected = self._SPARKLE_RATE * treble ** 1.5 * dt
        while expected > 0.0 and len(self._sparkles) < self._MAX_SPARKLES:
            if self._random.random() >= expected:
                break
            expected -= 1.0
            row, column = self._random.choice(self._key_cells)
            self._sparkles.append(_Sparkle(row, column, 0.6 + 0.4 * self._random.random()))

    # -------------------------------------------------------- rendering ---

    def _soft_band_at(self, position: float) -> float:
        """Eased level at `position` along the spectrum: 0.0 bass, 1.0 treble."""
        scaled = _clamp(position) * (len(self._soft) - 1)
        lower = int(scaled)
        upper = min(lower + 1, len(self._soft) - 1)
        return _lerp(self._soft[lower], self._soft[upper], scaled - lower)

    def _idle_glow_top(self, across: float, spread: float, elapsed: float) -> float:
        """A phantom spectrum standing in for the music, pumped by idle beats."""
        return (0.55
                + 0.2 * math.sin(elapsed * 1.3 + spread * 4.0)
                + 0.12 * math.sin(elapsed * 3.1 - across * 9.0 + 1.3)
                + 0.25 * self._kick)

    def _render_key(self, row: int, column: int, elapsed: float) -> RGB:
        key_x = physical_x(row, column)
        across = key_x / BOARD_WIDTH_UNITS
        spread = min(1.0, abs(across - 0.5) * 2)
        height = _height(row)

        music_top = (self._soft_band_at(spread) ** self._LEVEL_CURVE) * self._GLOW_REACH
        top = self._with_music(self._idle_glow_top(across, spread, elapsed), music_top)
        top += self._TYPING_GLOW * self._typing
        body = 1.0 if height <= top else _clamp(1.0 - (height - top) / self._GLOW_SOFTNESS)
        crest = math.exp(-((height - top) / self._CREST_WIDTH) ** 2) * _clamp(top * 1.5)

        mids = self._with_music(0.0, self._band_mean(MID_BANDS))
        shimmer = (self._SHIMMER_IDLE + self._SHIMMER_MIDS * mids) * (
            0.5 + 0.5 * math.sin(elapsed * 2.2 + key_x * 0.8 - row * 1.1))

        hue = self._hue + spread * self._HUE_ACROSS + height * 0.08
        level = _clamp(self._FLOOR + shimmer + self._BODY * body + self._KICK_LIFT * self._kick)
        color = scale_brightness(sample_palette(self._PALETTE, hue), level)
        color = _mix(color, _WHITE, crest * self._CREST_WHITENING)

        for halo in self._halos:
            light = self._halo_light(halo, key_x, row)
            if light > 0.02:
                color = _add_light(color, sample_palette(self._PALETTE, hue + halo.hue_shift), light)
                color = _mix(color, _WHITE, light * 0.25)

        for sparkle in self._sparkles:
            if sparkle.row == row and sparkle.column == column:
                glint = sparkle.strength * (1.0 - sparkle.age / self._SPARKLE_LIFETIME) ** 2
                color = _mix(color, _WHITE, glint * 0.85)

        flash = self._flashes.get((row, column), 0.0)
        if flash:
            color = _mix(color, _WHITE, flash * 0.9)
        return color

    def _halo_light(self, halo: _Halo, key_x: float, row: int) -> float:
        progress = halo.age / self._HALO_LIFETIME
        ring = _ring_light(key_x, row, halo.x, halo.row, halo.age * halo.speed,
                           self._HALO_WIDTH, self._HALO_ROW_STRETCH)
        return ring * halo.strength * (1.0 - progress) ** 1.6
