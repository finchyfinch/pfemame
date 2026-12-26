"""
Slots & Bios page (PanelSlots.py) built for real against saved MAME -listxml output (no MAME needed).
"""
import pytest

from conftest import load_fixture_xml


@pytest.fixture
def slots_page(wx_app, data_dir, tmp_path):
    import wx
    import PanelSlots
    import slot_model
    exe = str(tmp_path / 'mame.exe')
    PanelSlots._slot_model_cache[(exe, 'spectrum')] = slot_model.SlotModel(load_fixture_xml('spectrum'), 'spectrum')
    frame = wx.Frame(None)
    page = PanelSlots.PanelSlots(frame, 'game', [], '', 'spectrum', exe)
    yield page
    frame.Destroy()
    PanelSlots._slot_model_cache.pop((exe, 'spectrum'), None)


def tab_stops(page):
    """The slot rows' TAB stops in TAB order (wx tabs through siblings in the order of GetChildren)"""
    import wx
    # macOS adds its native wx.ScrollBar as a child of the scrolled window and it accepts keyboard focus - it isn't
    # one of the slot rows' controls
    return [child for child in page.slots_scrolled.GetChildren()
            if child.IsShown() and child.AcceptsFocusFromKeyboard() and not isinstance(child, wx.ScrollBar)]


def test_slot_names_are_labels_not_drop_downs(slots_page):
    # A machine's slots are fixed - only the device in each one is chosen, so a one-item drop-down made it look as
    # though something was missing
    import PanelSlots
    from custom_drop_down import ModernDropdown
    for row in slots_page.slot_rows:
        assert isinstance(row.cb1, PanelSlots.SlotNameLabel) and not isinstance(row.cb1, ModernDropdown)
        assert row.cb1.GetValue().endswith(row.slot_name)
        assert not row.cb1.AcceptsFocusFromKeyboard()                 # Not a TAB stop
    assert tab_stops(slots_page)[:2] == [slots_page.slot_rows[0].cb2, slots_page.slot_rows[0].btn_clear]


def test_sub_slot_rows_are_in_tab_order_under_their_slot(slots_page):
    row = next(r for r in slots_page.slot_rows if r.slot_name == 'exp')
    plusd = next(option for option in row.choices if option.name == 'plusd')
    slots_page._set_row_device(row, plusd)                  # Adds its fdc:0, fdc:1 and centronics rows below it

    names = [r.slot_name for r in slots_page.slot_rows]
    assert names.index('exp') < names.index(':fdc:0') < names.index('dma')
    expected = [control for r in slots_page.slot_rows for control in (r.cb1, r.cb2, r.btn_clear)
                if control.AcceptsFocusFromKeyboard()]
    # The new rows used to come after every other row (after dma) when tabbing
    assert tab_stops(slots_page) == expected


# ------------------------------------------------------------------------------------------------ BIOS, memory, no device
XML = """<mame><machine name="comp"><description>Computer</description>
<biosset name="v2" description="Version 2"/><biosset name="v1" description="Version 1"/>
<ramoption name="16K">16384</ramoption><ramoption name="48K" default="yes">49152</ramoption>
<slot name="isa1"><slotoption name="cga" devname="cga_card" default="yes"/></slot>
<slot name="isa2"><slotoption name="cga" devname="cga_card"/></slot></machine>
<machine name="cga_card" isdevice="yes"><description>CGA</description></machine></mame>"""


@pytest.fixture
def computer(wx_app, data_dir, tmp_path, monkeypatch):
    """computer(memory size) -> (page, {name: value} of what it sends)"""
    import wx
    import PanelSlots
    import slot_model
    frame = wx.Frame(None)
    PanelSlots._slot_model_cache['mame', 'comp'] = slot_model.SlotModel(XML, 'comp')
    sent = {}

    def call(func, *args, msg=None):
        if msg is None:
            func(*args) if 'SetValue' in getattr(func, '__name__', '') else None
        elif len(msg) == 2:
            sent[msg[0]] = msg[1]
    monkeypatch.setattr(PanelSlots.wx, 'CallAfter', call)
    yield lambda size: (PanelSlots.PanelSlots(frame, 'game', [], size, 'comp', 'mame'), sent)
    frame.Destroy()
    del PanelSlots._slot_model_cache['mame', 'comp']


def test_first_bios_is_shown_if_none_is_the_default(computer):
    page, _sent = computer('')
    assert page.cbBios.GetValue() == 'Version 2'            # The one MAME uses


def test_memory_size(computer):
    page, sent = computer('')
    assert (page.cbMemory.GetValue(), page.cbMemory.GetChoices()) == ('48K', ['16K', '48K'])
    page.cbMemory.SetValue('16K')
    page.on_control_changed()
    assert sent['pref_ramsize'] == '16K'
    page.cbMemory.SetValue('48K')                           # Left to MAME
    page.on_control_changed()
    assert sent['pref_ramsize'] == ''
    page, _sent = computer('4M')                            # Not one of its sizes: shown, so that it can be changed
    assert page.cbMemory.GetValue() == '4M'


def test_a_default_device_that_was_taken_out_is_sent(computer):
    page, sent = computer('')
    page.on_control_changed()
    assert sent['slot_rows'] == [('isa1', 'cga', '')]
    page._set_row_device(page.slot_rows[0], None)
    page.on_control_changed()
    assert sent['slot_rows'] == [('isa1', '', '')]          # But not isa2, which MAME leaves empty by itself
    page.on_reset_slots_to_empty()
    assert sent['slot_rows'] == [('isa1', '', '')]
