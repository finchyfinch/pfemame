#!/usr/bin/env python3

"""
A page of MAME options in the preferences window (see mame_options.py for the options and which page they are on).
"""

import wx
from pubsub import pub

import functions
import iniFile
import mame_options
from custom_drop_down import ModernDropdown, EVT_DROPDOWN_SELECTION
from mame_options import BOOL, CHOICE, DECIMAL, FOUND, FOUND_MANY, RANGE, MameOption

_ = functions.set_up_language()  # Set of the application language


class PluginChoice(wx.Panel):
    """A check box for each of the values that are there.  The value is the ticked ones, separated by commas."""

    def __init__(self, parent, names: list[str], value: str, on_change):
        super().__init__(parent)
        ticked = [name.strip() for name in value.split(',') if name.strip()]
        self.boxes = []
        sizer = wx.FlexGridSizer(cols=3, hgap=self.FromDIP(16), vgap=self.FromDIP(4))
        # One that is in the INI file but not there any more is still shown, so that it can be taken out
        for name in names + [name for name in ticked if name not in names]:
            box = wx.CheckBox(self, label=name)
            box.SetValue(name in ticked)
            box.Bind(wx.EVT_CHECKBOX, on_change)
            sizer.Add(box)
            self.boxes.append(box)
        self.SetSizer(sizer)

    def GetValue(self) -> str:
        return ','.join(box.GetLabel() for box in self.boxes if box.GetValue())


class PanelMameOptions(wx.ScrolledWindow):
    def __init__(self, parent, application_colors: dict, mode: str, system: str, groups: tuple[str, ...],
                 values: dict[str, str], path_to_mame_ini_file: str, path_executable: str):
        """
        :param mode:   'default' or 'game' - starts the names of the messages the values are sent in
        :param system: 'windows', 'linux' or 'mac'
        :param groups: the groups of options on this page
        :param values: {preferences attribute: value}
        """
        super().__init__(parent, style=wx.VSCROLL | wx.TAB_TRAVERSAL)
        self.SetScrollRate(0, self.FromDIP(12))
        self.colors = application_colors
        self.mode = mode
        self.system = system
        self.path_to_mame_ini_file = path_to_mame_ini_file
        self.path_executable = path_executable
        self.controls: dict[str, wx.Window] = {}        # {ini key: the control holding its value}
        self.labels: dict[str, wx.Window] = {}          # {ini key: the control showing its name}

        sizer = wx.BoxSizer(wx.VERTICAL)
        for index, group in enumerate(groups):
            if index:
                heading = wx.StaticText(self, label=_(mame_options.HEADINGS[group]))
                heading.SetFont(functions.get_font_info().global_font_bold)
                sizer.Add(heading, 0, wx.LEFT | wx.TOP, self.FromDIP(12))
            grid = wx.FlexGridSizer(cols=3, hgap=self.FromDIP(14), vgap=self.FromDIP(7))
            grid.AddGrowableCol(2, 1)
            for option in mame_options.options_of(group):
                self._add_option(grid, option, values[option.attr])
            sizer.Add(grid, 0, wx.EXPAND | wx.ALL, self.FromDIP(12))
        self.SetSizer(sizer)
        functions.set_colors(self, application_colors)

    # ------------------------------------------------------------------------------------------------------------------
    def _add_option(self, grid: wx.FlexGridSizer, option: MameOption, value: str) -> None:
        def changed(event):
            event.Skip()
            self._send(option)

        help_text = _(option.help) if option.help else ''
        # The name MAME knows it by, for those who look it up in MAME's documentation
        tip = f'{help_text}\n{option.ini_key}'.strip()
        name = wx.StaticText(self, label=_(option.label))
        control = self._create_control(option, value, changed)
        for window in (name, control):
            window.SetToolTip(tip)
        control.SetName(_(option.label))                # Read out by screen readers
        grid.Add(name, 0, wx.ALIGN_CENTRE_VERTICAL)
        grid.Add(control, 0, wx.ALIGN_CENTRE_VERTICAL)
        grid.Add(wx.StaticText(self, label=help_text), 0, wx.ALIGN_CENTRE_VERTICAL)
        self.controls[option.ini_key] = control
        self.labels[option.ini_key] = name

    def _create_control(self, option: MameOption, value: str, changed) -> wx.Window:
        if option.kind == BOOL:
            control = wx.CheckBox(self)
            control.SetValue(value == 'True')
            control.Bind(wx.EVT_CHECKBOX, changed)
        elif option.kind in (RANGE, DECIMAL):
            control = self._create_number(option, value, changed)
        elif option.kind == FOUND_MANY:
            control = PluginChoice(self, self._found(option), value, changed)
        elif option.kind in (CHOICE, FOUND):
            offered = (mame_options.choices(option.ini_key, self.system) if option.kind == CHOICE
                       else self._found(option))
            if value not in offered:                    # Set by hand, or of another version of MAME
                offered.append(value)
            control = ModernDropdown(self, value=value, choices=offered, size=self.FromDIP(wx.Size(190, 25)))
            control.SetHint('')
            control.Bind(EVT_DROPDOWN_SELECTION, changed)
        else:
            control = wx.TextCtrl(self, value=value, size=self.FromDIP(wx.Size(260, -1)))
            control.Bind(wx.EVT_TEXT, changed)
        return control

    def _create_number(self, option: MameOption, value: str, changed) -> wx.Window:
        whole = option.kind == RANGE
        try:
            number = int(value) if whole else float(value)
        except ValueError:
            number = int(option.default) if whole else float(option.default)
        # MAME accepts more than is offered, so a value set by hand is not changed
        low, high = min(option.low, number), max(option.high, number)
        size = self.FromDIP(wx.Size(110, -1)) if self.system == 'windows' else wx.DefaultSize
        if whole:
            control = wx.SpinCtrl(self, min=int(low), max=int(high), initial=number, size=size)
            control.Bind(wx.EVT_SPINCTRL, changed)
            control.Bind(wx.EVT_TEXT, changed)
        else:
            control = wx.SpinCtrlDouble(self, min=low, max=high, initial=number,
                                        inc=0.1 if option.high > 1 else 0.05, size=size)
            control.SetDigits(2)
            control.Bind(wx.EVT_SPINCTRLDOUBLE, changed)
            control.Bind(wx.EVT_TEXT, changed)
        # The wheel scrolls the page: it must not change a number that happens to be under the pointer
        control.Bind(wx.EVT_MOUSEWHEEL, lambda event: self.GetEventHandler().ProcessEvent(event))
        return control

    def _found(self, option: MameOption) -> list[str]:
        ini_key, default = mame_options.FOUND_FOLDERS[option.ini_key]
        value = iniFile.get_from_mameini(ini_key, self.path_to_mame_ini_file) or default
        return mame_options.found_choices(option.ini_key, functions.split_mame_paths(value, self.path_executable))

    # ------------------------------------------------------------------------------------------------------------------
    def value_of(self, option: MameOption) -> str:
        value = self.controls[option.ini_key].GetValue()
        if option.kind == DECIMAL:
            return mame_options.format_decimal(value)
        return str(value).strip()                       # A check box gives 'True' or 'False'

    def _send(self, option: MameOption) -> None:
        """Tell the preferences window about a changed value, and to save it."""
        wx.CallAfter(pub.sendMessage, self.mode + '_set_variable', msg=[option.attr, self.value_of(option)])
        wx.CallAfter(pub.sendMessage, self.mode + '_update_ini')

    # ------------------------------------------------------------------------------------------------------------------
    def mark(self, found: set[str], current: str = '') -> None:
        """Show which options were found, and scroll to the current one (names as in the INI file)."""
        for key, label in self.labels.items():
            font = label.GetFont()
            font.SetWeight(wx.FONTWEIGHT_BOLD if key in found else wx.FONTWEIGHT_NORMAL)
            label.SetFont(font)
            is_current = key == current
            label.SetForegroundColour(self.colors['selected_row' if is_current else 'text'])
            label.SetBackgroundColour(self.colors['selected_row_background' if is_current else 'text_background'])
            label.Refresh()
        self.Layout()
        if current in self.controls:
            unit = self.GetScrollPixelsPerUnit()[1]
            top = self.CalcUnscrolledPosition(self.controls[current].GetPosition()).y
            self.Scroll(-1, max(0, (top - self.GetClientSize().height // 2) // unit))
