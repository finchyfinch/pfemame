"""Play with options: saved state, inputs and video (play_options.py)."""
import os

import pytest

import play_options


@pytest.fixture
def dialog(wx_app, data_dir, tmp_path):
    import wx
    for name in ('sta/pacman/auto.sta', 'sta/pacman/1.sta', 'sta/galaga/2.sta', 'inp/other.inp', 'inp/pacman.inp',
                 'inp/notes.txt', 'snap/pacman.avi'):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'')
    os.utime(tmp_path / 'sta/pacman/auto.sta', (1, 1))
    frame = wx.Frame(None)
    yield play_options.PlayOptions(frame, 'Pac-Man', 'pacman', str(tmp_path / 'sta'), str(tmp_path / 'inp'),
                                   str(tmp_path / 'snap'))
    frame.Destroy()


def test_what_is_offered(dialog):
    assert dialog.state.GetChoices() == ['', '1', 'auto']                      # Newest first, only this ROM's
    assert dialog.playback.GetChoices() == ['', 'pacman', 'other']
    assert (dialog.record_name.GetValue(), dialog.video_name.GetValue()) == ('pacman-2', 'pacman-2')
    assert dialog.options() == () and not dialog.problem()


def test_a_video_of_a_recording(dialog):
    dialog.playback.SetValue('pacman')
    dialog.video.SetValue(True)
    dialog.video_name.SetValue('my run.avi')
    assert not dialog.problem()
    assert dialog.options() == ('-playback', 'pacman.inp', '-aviwrite', 'my run.avi')
    dialog.record.SetValue(True)
    assert dialog.problem()                                                    # Not both


def test_nothing_is_overwritten(dialog):
    dialog.state.SetValue('auto')
    dialog.record.SetValue(True)
    dialog.video.SetValue(True)
    assert dialog.options() == ('-state', 'auto', '-record', 'pacman-2.inp', '-aviwrite', 'pacman-2.avi')
    dialog.video_name.SetValue('pacman')
    assert 'pacman.avi' in dialog.problem()


@pytest.mark.parametrize('name, ok', [('a b', True), ('', False), ('-window', False), ('..', False), ('x/y', False),
                                      ('x\\y', False), ('a:b', False)])
def test_file_names(name, ok):
    assert play_options.is_file_name(name) is ok
