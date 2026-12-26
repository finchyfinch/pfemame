#!/usr/bin/env python3

"""
The MAME options that can be set in the preferences window, in one table: the pages (PanelMameOptions.py), mame.ini and
the ROM INI files (preferences_model.py) all follow from it.  Checked against MAME 0.289, the oldest version supported.

This module has no wxPython dependency.
"""

import json
import os
from typing import NamedTuple


def N_(text: str) -> str:
    """Marks a string for translation (it is translated where it is displayed)."""
    return text


# What kind of value an option has
BOOL = 'bool'               # 1 / 0 in the INI file, held as 'True' / 'False'
CHOICE = 'choice'           # One of a list (a value that is not in the list, e.g. from a newer MAME, is kept)
RANGE = 'range'             # A whole number from low to high
DECIMAL = 'decimal'         # A number with decimals from low to high
TEXT = 'text'
FOUND = 'found'             # One of the files that are there - see found_choices
FOUND_MANY = 'found many'   # Several of them, separated by commas


class MameOption(NamedTuple):
    attr: str               # Preferences attribute (the name the notebook pages send values for)
    ini_key: str            # Option name in mame.ini / ROM INI files
    kind: str
    default: str            # MAME's default, as it is in an INI file
    group: str
    label: str
    help: str = ''
    low: float = 0
    high: float = 0

    @property
    def is_bool(self) -> bool:
        return self.kind == BOOL

    @property
    def held_default(self) -> str:
        """The default in the form the window holds it."""
        return str(self.default == '1') if self.is_bool else self.default


# The pages of the preferences window: (title, the groups on it)
PAGES = ((N_('Video'), ('Video', 'Rotation')),
         (N_('Sound'), ('Sound',)),
         (N_('Input'), ('Input', 'Analog controls')),
         (N_('Performance'), ('Performance',)),
         (N_('Saving'), ('Saving',)),
         (N_('Computers'), ('Computers',)),
         (N_('Miscellaneous'), ('Miscellaneous', 'Debugging')))
# Headings of the second group on a page
HEADINGS = {'Rotation': N_('Rotation'), 'Analog controls': N_('Analog controls'), 'Debugging': N_('Debugging')}
MACHINE_GROUP = 'BIOS'      # Options that depend on the machine: they are on its Slots page

# Every option pfeMAME manages.  Anything else in an INI file is left as it is.
MAME_OPTIONS = (
    MameOption('pref_window', 'window', BOOL, '0', 'Video', N_('Run in a window'),
               N_('Run in a window instead of full screen')),
    MameOption('pref_maximize', 'maximize', BOOL, '1', 'Video', N_('Start with a large window'),
               N_('Otherwise the window is as small as the game')),
    MameOption('pref_video', 'video', CHOICE, 'auto', 'Video', N_('Video system'),
               N_('How MAME draws the picture')),
    MameOption('pref_keepaspect', 'keepaspect', BOOL, '1', 'Video', N_('Keep the shape of the picture'),
               N_('Do not stretch it to fill the screen')),
    MameOption('pref_unevenstretch', 'unevenstretch', BOOL, '1', 'Video', N_('Enlarge to any size'),
               N_('Off = only whole multiples of the original, which looks more even')),
    MameOption('pref_filter', 'filter', BOOL, '1', 'Video', N_('Smooth picture'),
               N_('Off = hard edges between pixels')),
    MameOption('pref_prescale', 'prescale', RANGE, '1', 'Video', N_('Sharper enlarging'),
               N_('Enlarge this many times before smoothing'), 1, 8),
    MameOption('pref_effect', 'effect', FOUND, 'none', 'Video', N_('Screen overlay'),
               N_('Scan lines or a mask from the artwork folder')),
    MameOption('pref_artwork_crop', 'artwork_crop', BOOL, '0', 'Video', N_('Crop displayed artwork'),
               N_('Crop artwork to the game screen area only')),
    MameOption('pref_brightness', 'brightness', DECIMAL, '1.0', 'Video', N_('Brightness'),
               '', 0.1, 2),
    MameOption('pref_contrast', 'contrast', DECIMAL, '1.0', 'Video', N_('Contrast'),
               '', 0.1, 2),
    MameOption('pref_gamma', 'gamma', DECIMAL, '1.0', 'Video', N_('Gamma'),
               '', 0.1, 3),
    MameOption('pref_waitvsync', 'waitvsync', BOOL, '0', 'Video', N_('Vertical sync'),
               N_('Prevents torn pictures')),
    MameOption('pref_syncrefresh', 'syncrefresh', BOOL, '0', 'Video', N_("Follow the screen's refresh rate"),
               N_('Smoother scrolling, but the game can run a little too fast or too slow')),
    MameOption('pref_lowlatency', 'lowlatency', BOOL, '0', 'Video', N_('Low latency'),
               N_('Answers faster to the controls. Best with a screen that has a variable refresh rate')),
    MameOption('pref_switchres', 'switchres', BOOL, '0', 'Video', N_('Change the screen resolution'),
               N_("In full screen, use the resolution closest to the game's")),
    MameOption('pref_numscreens', 'numscreens', RANGE, '1', 'Video', N_('Windows'),
               N_('For machines with several screens'), 1, 4),
    MameOption('pref_bgfx_backend', 'bgfx_backend', CHOICE, 'auto', 'Video', N_('BGFX backend'),
               N_('Rendering backend used by the bgfx video system')),
    MameOption('pref_bgfx_screenchains', 'bgfx_screen_chains', CHOICE, '', 'Video', N_('BGFX screen chains'),
               N_('Shader chain applied to each display')),
    MameOption('pref_bgfx_shadowmask', 'bgfx_shadow_mask', CHOICE, 'slot-mask.png', 'Video', N_('BGFX shadow mask'),
               N_('Shadow mask effect picture')),
    MameOption('pref_beam_width_max', 'beam_width_max', DECIMAL, '1.0', 'Video', N_('Line width of vector games'),
               N_('For games such as Asteroids'), 0.1, 5),
    MameOption('pref_flicker', 'flicker', DECIMAL, '0', 'Video', N_('Flicker of vector games'),
               '', 0, 1),
    MameOption('pref_autoror', 'autoror', BOOL, '0', 'Rotation', N_('Turn vertical games right'),
               N_('For a screen that stands on its side')),
    MameOption('pref_autorol', 'autorol', BOOL, '0', 'Rotation', N_('Turn vertical games left'),
               N_('For a screen that stands on its side')),
    MameOption('pref_ror', 'ror', BOOL, '0', 'Rotation', N_('Turn right'),
               ''),
    MameOption('pref_rol', 'rol', BOOL, '0', 'Rotation', N_('Turn left'),
               ''),
    MameOption('pref_flipx', 'flipx', BOOL, '0', 'Rotation', N_('Mirror left to right'),
               ''),
    MameOption('pref_flipy', 'flipy', BOOL, '0', 'Rotation', N_('Mirror top to bottom'),
               N_('For cocktail tables')),
    MameOption('pref_sound_samples', 'samples', BOOL, '1', 'Sound', N_('Use sample files'),
               N_('Use sound samples if they are available')),
    MameOption('pref_sound_samplerate', 'samplerate', CHOICE, '48000', 'Sound', N_('Sample rate'),
               N_('Lower rates need less processing power')),
    MameOption('pref_sound_volume', 'volume', RANGE, '0', 'Sound', N_('Volume (dB)'),
               N_('Startup volume in decibels'), -30, 0),
    MameOption('pref_sound_subsystem', 'sound', CHOICE, 'auto', 'Sound', N_('Sound system'),
               N_('Which sound output to use')),
    MameOption('pref_sound_latency', 'audio_latency', DECIMAL, '0', 'Sound', N_('Audio latency'),
               N_('Raise this if the sound crackles'), 0, 5),
    MameOption('pref_use_joystick', 'joystick', BOOL, '1', 'Input', N_('Use joystick'),
               N_('Enable joysticks and gamepads')),
    MameOption('pref_joystick_deadzone', 'joystick_deadzone', DECIMAL, '0.15', 'Input', N_('Joystick dead zone'),
               N_('How far a stick has to move before it counts'), 0, 1),
    MameOption('pref_joystick_saturation', 'joystick_saturation', DECIMAL, '0.85', 'Input', N_('Joystick end zone'),
               N_('Where a stick counts as fully pushed'), 0, 1),
    MameOption('pref_joystick_contradictory', 'joystick_contradictory', BOOL, '0', 'Input',
               N_('Allow opposite directions together'), N_('Left with right, or up with down')),
    MameOption('pref_use_mouse', 'mouse', BOOL, '0', 'Input', N_('Use mouse'),
               N_('Enable the mouse for games that can use it')),
    MameOption('pref_multimouse', 'multimouse', BOOL, '0', 'Input', N_('Tell several mice apart'),
               N_('For two trackballs or spinners')),
    MameOption('pref_multikeyboard', 'multikeyboard', BOOL, '0', 'Input', N_('Tell several keyboards apart'),
               N_('For arcade controls that work as keyboards')),
    MameOption('pref_use_lightgun', 'lightgun', BOOL, '0', 'Input', N_('Use lightgun'),
               N_('Enable a lightgun. Do not combine with the mouse')),
    MameOption('pref_ctrlr', 'ctrlr', FOUND, '', 'Input', N_('Controller file'),
               N_('Ready-made controls from the controller files folder')),
    MameOption('pref_steadykey', 'steadykey', BOOL, '0', 'Input', N_('Easier button combinations'),
               N_('For keyboards that miss buttons pressed together. Controls answer a little slower')),
    MameOption('pref_coin_impulse', 'coin_impulse', RANGE, '0', 'Input', N_('Length of a coin pulse'),
               N_('Raise this if coins are not counted. 0 = as the game wants, -1 = off'), -1, 20),
    MameOption('pref_background_input', 'background_input', BOOL, '0', 'Input', N_('Controls work in the background'),
               N_('Also when another window is in front')),
    MameOption('pref_osd_key', 'uimodekey', CHOICE, 'auto', 'Input', N_('UI mode key'),
               N_("Key that toggles MAME's own keys in computer systems")),
    MameOption('pref_paddle_device', 'paddle_device', CHOICE, 'keyboard', 'Analog controls', N_('Paddle'),
               N_('Switched on by itself for games with this control')),
    MameOption('pref_adstick_device', 'adstick_device', CHOICE, 'keyboard', 'Analog controls', N_('Analog stick'),
               N_('Switched on by itself for games with this control')),
    MameOption('pref_pedal_device', 'pedal_device', CHOICE, 'keyboard', 'Analog controls', N_('Pedal'),
               N_('Switched on by itself for games with this control')),
    MameOption('pref_dial_device', 'dial_device', CHOICE, 'keyboard', 'Analog controls', N_('Dial or spinner'),
               N_('Switched on by itself for games with this control')),
    MameOption('pref_trackball_device', 'trackball_device', CHOICE, 'keyboard', 'Analog controls', N_('Trackball'),
               N_('Switched on by itself for games with this control')),
    MameOption('pref_lightgun_device', 'lightgun_device', CHOICE, 'keyboard', 'Analog controls', N_('Light gun'),
               N_('Switched on by itself for games with this control')),
    MameOption('pref_positional_device', 'positional_device', CHOICE, 'keyboard', 'Analog controls',
               N_('Positional control'), N_('Switched on by itself for games with this control')),
    MameOption('pref_mouse_device', 'mouse_device', CHOICE, 'mouse', 'Analog controls', N_('Mouse'),
               N_('Switched on by itself for games with this control')),
    MameOption('pref_throttle', 'throttle', BOOL, '1', 'Performance', N_('Normal speed'),
               N_('Off = as fast as this computer can')),
    MameOption('pref_speed', 'speed', DECIMAL, '1.0', 'Performance', N_('Speed'),
               N_('0.5 = half as fast, 2 = twice as fast'), 0.1, 5),
    MameOption('pref_auto_frame_skip', 'autoframeskip', BOOL, '0', 'Performance', N_('Automatic frame skip'),
               N_('Skip frames to keep full speed on slow machines')),
    MameOption('pref_frameskip', 'frameskip', RANGE, '0', 'Performance', N_('Frame skip'),
               N_('Pictures left out of every 12'), 0, 10),
    MameOption('pref_autosave', 'autosave', BOOL, '0', 'Saving', N_('Go on where I stopped'),
               N_('Save on exit and load at the next start, for games that can')),
    MameOption('pref_nvram_save', 'nvram_save', BOOL, '1', 'Saving', N_('Keep high scores and settings'),
               N_("The machine's own memory (NVRAM)")),
    MameOption('pref_rewind', 'rewind', BOOL, '0', 'Saving', N_('Rewind'),
               N_('Pause and go back picture by picture with Left Shift and ~')),
    MameOption('pref_rewind_capacity', 'rewind_capacity', RANGE, '100', 'Saving', N_('Memory for rewinding (MB)'),
               '', 1, 2048),
    MameOption('pref_natural', 'natural', BOOL, '0', 'Computers', N_('Natural keyboard'),
               N_("Keys type what is printed on this computer's keyboard")),
    MameOption('pref_ui_active', 'ui_active', BOOL, '0', 'Computers', N_("MAME's own keys at the start"),
               N_('Such as Tab and Esc, on computers with a keyboard')),
    MameOption('pref_autoboot_command', 'autoboot_command', TEXT, '', 'Computers', N_('Type at the start'),
               N_('For example  LOAD ""\\n  where \\n is the Enter key')),
    MameOption('pref_autoboot_delay', 'autoboot_delay', RANGE, '0', 'Computers', N_('Seconds before typing'),
               '', 0, 60),
    MameOption('pref_cheat', 'cheat', BOOL, '0', 'Miscellaneous', N_('Enable cheats'),
               N_('Load cheats from the cheat folder')),
    MameOption('pref_plugins', 'plugins', BOOL, '1', 'Miscellaneous', N_('Allow plugins'),
               ''),
    MameOption('pref_plugin', 'plugin', FOUND_MANY, '', 'Miscellaneous', N_('Plugins'),
               N_('Extras such as hiscore, which keeps high scores of games that forget them')),
    MameOption('pref_skip_game_info', 'skip_gameinfo', BOOL, '0', 'Miscellaneous', N_('Skip game information'),
               N_('Skip the information screen when a game starts')),
    MameOption('pref_confirm_quit', 'confirm_quit', BOOL, '0', 'Miscellaneous', N_('Ask before closing'),
               ''),
    MameOption('pref_language', 'language', FOUND, '', 'Miscellaneous', N_("Language of MAME's menus"),
               ''),
    MameOption('pref_logfile', 'log', BOOL, '0', 'Debugging', N_('Write MAME log file'),
               N_("Write MAME's log messages to error.log")),
    MameOption('pref_verbose', 'verbose', BOOL, '0', 'Debugging', N_('Show diagnostic messages'),
               N_("Show MAME's diagnostics in the messages window")),
    MameOption('pref_bios', 'bios', TEXT, '', 'BIOS', N_('BIOS'),
               N_('BIOS set used by this machine')),
    MameOption('pref_ramsize', 'ramsize', TEXT, '', 'BIOS', N_('Memory'),
               N_('Size of the RAM of this machine')),
)

# Options MAME no longer has.  They are taken out of an INI file when it is saved: MAME warns about them at every start.
OBSOLETE_OPTIONS = ('offscreen_reload',)

_DEVICES = ['none', 'keyboard', 'mouse', 'lightgun', 'joystick']
_CHOICES = {
    'video': {'windows': ['auto', 'gdi', 'd3d', 'opengl', 'bgfx', 'none'],
              '': ['auto', 'soft', 'opengl', 'bgfx', 'accel', 'none']},
    'sound': {'windows': ['auto', 'wasapi', 'xaudio2', 'portaudio', 'sdl', 'none'],
              'mac': ['auto', 'coreaudio', 'portaudio', 'sdl', 'none'],
              '': ['auto', 'pipewire', 'pulse', 'portaudio', 'sdl', 'none']},
    'bgfx_backend': {'windows': ['auto', 'd3d9', 'd3d11', 'd3d12', 'opengl', 'vulkan'],
                     '': ['auto', 'opengl', 'gles', 'metal', 'vulkan']},
    'bgfx_screen_chains': ['', 'default', 'unfiltered', 'hlsl', 'crt-geom', 'crt-geom-deluxe', 'lcd-grid', 'eagle',
                           'super-eagle', 'hqx/hq2x', 'hqx/hq3x', 'hqx/hq4x', 'xbr/xbr-lv2'],
    'bgfx_shadow_mask': ['slot-mask.png', 'slot-mask-aligned.png', 'aperture-grille.png', 'aperture-1x2rb.png',
                         'shadow-mask.png', 'adapter-mask.png'],
    'samplerate': ['11025', '22050', '44100', '48000', '96000', '192000'],
    'uimodekey': ['auto', 'SCRLOCK', 'DEL', 'INSERT', 'HOME', 'END', 'PGUP', 'PGDN', 'PAUSE', 'RALT', 'RCONTROL'],
    'paddle_device': _DEVICES, 'adstick_device': _DEVICES, 'pedal_device': _DEVICES, 'dial_device': _DEVICES,
    'trackball_device': _DEVICES, 'lightgun_device': _DEVICES, 'positional_device': _DEVICES,
    'mouse_device': _DEVICES,
}
# Made for developers, or of no use on their own
_HIDDEN_PLUGINS = {'console', 'dummy', 'gdbstub', 'layout', 'portname', 'vector'}


def choices(key: str, platform: str) -> list[str]:
    """The values offered for an option of the CHOICE kind.  platform: 'windows', 'linux' or 'mac'."""
    offered = _CHOICES[key]
    return list(offered if isinstance(offered, list) else offered.get(platform, offered['']))


# Where the files are for options of the FOUND and FOUND_MANY kinds: (option with the folders, MAME's default for it)
FOUND_FOLDERS = {'ctrlr': ('ctrlrpath', 'ctrlr'), 'effect': ('artpath', 'artwork'),
                 'language': ('languagepath', 'language'), 'plugin': ('pluginspath', 'plugins')}


def found_choices(key: str, folders: list[str]) -> list[str]:
    """The values offered for an option of the FOUND or FOUND_MANY kind: the files in the folders MAME looks in."""
    names = set()
    for folder in folders:
        try:
            entries = os.listdir(folder)
        except OSError:
            continue
        for entry in entries:
            path, (stem, extension) = os.path.join(folder, entry), os.path.splitext(entry)
            if key == 'language':
                if os.path.isfile(os.path.join(path, 'strings.mo')):
                    names.add(entry)
            elif key == 'plugin':
                if entry not in _HIDDEN_PLUGINS and _is_plugin(path):
                    names.add(entry)
            elif extension.lower() == ('.cfg' if key == 'ctrlr' else '.png'):
                names.add(stem)
    first = {'effect': ['none'], 'plugin': []}.get(key, [''])
    return first + sorted(names - set(first), key=str.lower)


def _is_plugin(folder: str) -> bool:
    try:
        with open(os.path.join(folder, 'plugin.json'), encoding='utf-8') as handle:
            return json.load(handle)['plugin']['type'] == 'plugin'
    except (OSError, ValueError, KeyError, TypeError):
        return False


def format_decimal(value: float) -> str:
    """A number the way MAME writes it: 1.0, 0.15"""
    text = f'{value:.2f}'
    return text[:-1] if text.endswith('0') else text


def value_problem(option: MameOption, value: str) -> bool:
    """True if the value is one MAME could not read."""
    value = str(value).strip()
    if option.kind in (RANGE, DECIMAL):
        try:
            number = int(value) if option.kind == RANGE else float(value)
        except ValueError:
            return True
        return not option.low <= number <= option.high
    if option.kind == TEXT:
        # MAME takes a pair of quotes round the whole value away, others are typed
        return value.startswith('"') or '#' in value or any(ord(c) < 32 for c in value)
    return False


def options_with(words: str, translate=lambda text: text) -> list[MameOption]:
    """The options of the preferences pages that fit all the words, in the order they are shown."""
    wanted = words.lower().split()
    found = []
    for _title, groups in PAGES if wanted else ():
        for group in groups:
            for option in options_of(group):
                text = f'{option.ini_key} {option.label} {translate(option.label)} {translate(group)}'
                text += f' {translate(option.help)}' if option.help else ''
                if all(word in text.lower() for word in wanted):
                    found.append(option)
    return found


def options_of(group: str) -> list[MameOption]:
    return [option for option in MAME_OPTIONS if option.group == group]
