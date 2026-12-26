"""The pages of MAME options in the preferences window (PanelMameOptions.py)."""
import pytest

import mame_options


@pytest.fixture
def pages(wx_app, data_dir, tmp_path, monkeypatch):
    """Every page, with MAME's defaults.  pages.sent = the messages the controls send."""
    import wx
    import functions
    import PanelMameOptions
    plugin = tmp_path / 'plugins' / 'hiscore'
    plugin.mkdir(parents=True)
    (plugin / 'plugin.json').write_text('{"plugin": {"type": "plugin"}}', encoding='utf-8')
    (tmp_path / 'mame.ini').write_text('pluginspath plugins\n', encoding='utf-8')
    (tmp_path / 'mame.exe').write_bytes(b'')
    sent = []
    monkeypatch.setattr(PanelMameOptions.wx, 'CallAfter', lambda _func, topic, msg=None: sent.append((topic, msg)))
    frame = wx.Frame(None)
    values = {option.attr: option.held_default for option in mame_options.MAME_OPTIONS}
    values.update(pref_sound_volume='-40', pref_video='newvideo', pref_plugin='hiscore,gone', pref_cheat='True')

    class Pages(list):
        def control(self, key):
            return next(page.controls[key] for page in self if key in page.controls)

        def change(self, key, event_type, value=None):
            control = self.control(key)
            if value is not None:
                control.SetValue(value)
            sent.clear()
            control.ProcessEvent(wx.PyCommandEvent(event_type.typeId, control.GetId()))
            return sent[0][1]

    result = Pages(PanelMameOptions.PanelMameOptions(
        frame, functions.get_application_colors(), 'default', 'windows', groups, values,
        str(tmp_path / 'mame.ini'), str(tmp_path / 'mame.exe')) for _title, groups in mame_options.PAGES)
    result.sent = sent
    yield result
    frame.Destroy()


def test_every_option_has_a_control_showing_its_value(pages):
    for page, (_title, groups) in zip(pages, mame_options.PAGES):
        for option in (o for group in groups for o in mame_options.options_of(group)):
            value = page.value_of(option)
            expected = {'volume': '-40', 'video': 'newvideo', 'plugin': 'hiscore,gone', 'cheat': 'True'}.get(
                option.ini_key, option.held_default)
            if option.kind == mame_options.DECIMAL:
                value, expected = float(value), float(expected)
            assert value == expected, option.ini_key        # A value that is not offered is kept too


def test_a_change_sends_only_that_option(pages):
    import wx
    from custom_drop_down import EVT_DROPDOWN_SELECTION
    assert pages.change('throttle', wx.EVT_CHECKBOX, False) == ['pref_throttle', 'False']
    assert pages.sent[1:] == [('default_update_ini', None)]
    assert pages.change('speed', wx.EVT_SPINCTRLDOUBLE, 1.5) == ['pref_speed', '1.5']
    assert pages.change('frameskip', wx.EVT_SPINCTRL, 3) == ['pref_frameskip', '3']
    assert pages.change('sound', EVT_DROPDOWN_SELECTION, 'wasapi') == ['pref_sound_subsystem', 'wasapi']
    assert pages.change('autoboot_command', wx.EVT_TEXT, 'LOAD ""\\n')[1] == 'LOAD ""\\n'


def test_found_options_are_marked(pages):
    import wx
    video = pages[0]
    video.mark({'gamma', 'contrast'}, 'gamma')
    bold = {key for key, label in video.labels.items() if label.GetFont().GetWeight() == wx.FONTWEIGHT_BOLD}
    assert bold == {'gamma', 'contrast'}
    assert video.labels['gamma'].GetBackgroundColour() != video.labels['contrast'].GetBackgroundColour()
    video.mark(set())
    assert all(label.GetFont().GetWeight() == wx.FONTWEIGHT_NORMAL for label in video.labels.values())


def test_tab_goes_top_to_bottom(pages):
    """wx tabs through a window's children in the order they were created."""
    for page in pages:
        controls = list(page.controls.values())
        assert [child for child in page.GetChildren() if child in controls] == controls
