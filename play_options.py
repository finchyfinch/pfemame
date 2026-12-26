#!/usr/bin/env python3

"""
Play with options: start a ROM with a saved state, record or play back the inputs, and save a video, in any combination
that makes sense.  The result is a list of MAME command line options.
"""

import os
import re

import wx

import functions
from custom_drop_down import ModernDropdown

_ = functions.set_up_language()


# ----------------------------------------------------------------------------------------------------------------------
def files_by_age(folder: str, extension: str) -> list[str]:
    """The names, without the extension, of the files in a folder - the newest first."""
    found = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                stem, entry_extension = os.path.splitext(entry.name)
                if entry_extension.lower() == extension and entry.is_file():
                    found.append((-entry.stat().st_mtime, stem))
    except OSError:
        pass
    return [name for _age, name in sorted(found)]


def is_file_name(name: str) -> bool:
    """MAME puts the file in its own folder, so only a name can be given.  One with a '-' first is taken for an option."""
    return bool(name) and not name.startswith('-') and name == name.strip(' .') and not re.search(
        r'[<>:"/\\|?*\x00-\x1f]', name)


def free_name(name: str, folder: str, extension: str) -> str:
    """name, or name-2, name-3... if there is such a file already."""
    candidate, number = name, 1
    while os.path.exists(os.path.join(folder, candidate + extension)):
        number += 1
        candidate = f'{name}-{number}'
    return candidate


class PlayOptions(wx.Dialog):
    def __init__(self, parent, title: str, rom_file_name: str, state_folder: str, input_folder: str,
                 snapshot_folder: str):
        """
        :param title:         what is played
        :param rom_file_name: its ROM set, for the names of new files
        The folders are those MAME keeps saved states (below it one for each ROM set), inputs and videos in.
        """
        super().__init__(parent, title=_('Play with options'), style=wx.DEFAULT_DIALOG_STYLE)
        self.input_folder, self.snapshot_folder = input_folder, snapshot_folder
        states = files_by_age(os.path.join(state_folder, rom_file_name), '.sta')
        recordings = files_by_age(input_folder, '.inp')
        # Those that are most likely for this ROM first (MAME only plays back a file of the same ROM)
        recordings.sort(key=lambda name: not name.lower().startswith(rom_file_name.lower()))

        grid = wx.FlexGridSizer(cols=2, hgap=self.FromDIP(12), vgap=self.FromDIP(10))
        grid.AddGrowableCol(1, 1)
        self.state = self._add(grid, _('Start with a saved state'), self._list_of(states))
        self.playback = self._add(grid, _('Play back a recording'), self._list_of(recordings))
        self.record = wx.CheckBox(self, label=_('Record what I play'))
        self.record_name = self._add(grid, self.record,
                                     wx.TextCtrl(self, value=free_name(rom_file_name, input_folder, '.inp')))
        self.video = wx.CheckBox(self, label=_('Save a video'))
        self.video_name = self._add(grid, self.video,
                                    wx.TextCtrl(self, value=free_name(rom_file_name, snapshot_folder, '.avi')))
        self.video_name.SetToolTip(_("File in MAME's snapshot folder"))

        grid.AddSpacer(0)
        grid.Add(wx.StaticText(self, label=_('Picture and sound as an AVI file. Such files are large')))

        heading = wx.StaticText(self, label=title)
        heading.SetFont(functions.get_font_info().global_font_bold)
        sizer = wx.BoxSizer(wx.VERTICAL)
        border = self.FromDIP(14)
        sizer.Add(heading, 0, wx.LEFT | wx.RIGHT | wx.TOP, border)
        sizer.Add(grid, 0, wx.EXPAND | wx.ALL, border)
        buttons = self.CreateButtonSizer(wx.OK | wx.CANCEL)
        play = self.FindWindow(wx.ID_OK)
        play.SetLabel(_('Play'))
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, border)
        functions.set_colors(self, functions.get_application_colors())
        self.SetSizerAndFit(sizer)
        self.CentreOnParent()

        self.record.Bind(wx.EVT_CHECKBOX, self.on_change)
        self.video.Bind(wx.EVT_CHECKBOX, self.on_change)
        play.Bind(wx.EVT_BUTTON, self.on_play)
        self.on_change(None)

    def _add(self, grid: wx.FlexGridSizer, label: str | wx.CheckBox, control: wx.Window) -> wx.Window:
        name = wx.StaticText(self, label=label) if isinstance(label, str) else label
        grid.Add(name, 0, wx.ALIGN_CENTRE_VERTICAL)
        grid.Add(control, 1, wx.EXPAND)
        return control

    def _list_of(self, names: list[str]) -> ModernDropdown:
        control = ModernDropdown(self, value='', choices=['', *names], size=self.FromDIP(wx.Size(280, 25)))
        control.SetHint('')
        control.Enable(bool(names))
        return control

    def on_change(self, _event) -> None:
        self.record_name.Enable(self.record.GetValue())
        self.video_name.Enable(self.video.GetValue())

    # ------------------------------------------------------------------------------------------------------------------
    def problem(self) -> str:
        """Why it can't be started like this, or ''."""
        if self.record.GetValue() and self.playback.GetValue():
            return _('Choose either to record or to play back, not both.')
        for box, control, folder, extension in ((self.record, self.record_name, self.input_folder, '.inp'),
                                                (self.video, self.video_name, self.snapshot_folder, '.avi')):
            if not box.GetValue():
                continue
            name = self._name(control, extension)
            if not is_file_name(name):
                return _("'{}' is not a file name").format(name)
            if os.path.exists(os.path.join(folder, name + extension)):
                return _('There is a recording called {} already. Choose another name').format(name + extension)
        return ''

    @staticmethod
    def _name(control: wx.TextCtrl, extension: str) -> str:
        name = control.GetValue().strip()
        return name[:-len(extension)] if name.lower().endswith(extension) else name

    def options(self) -> tuple[str, ...]:
        """What to start MAME with."""
        result = []
        if self.state.GetValue():
            result += ['-state', self.state.GetValue()]
        if self.playback.GetValue():
            result += ['-playback', f'{self.playback.GetValue()}.inp']
        if self.record.GetValue():
            result += ['-record', f"{self._name(self.record_name, '.inp')}.inp"]
        if self.video.GetValue():
            result += ['-aviwrite', f"{self._name(self.video_name, '.avi')}.avi"]
        return tuple(result)

    def on_play(self, event) -> None:
        problem = self.problem()
        if problem:
            wx.MessageBox(problem, _('Play with options'), wx.OK | wx.ICON_INFORMATION, self)
        else:
            event.Skip()
