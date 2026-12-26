"""Every way MAME accepts ROM sets, CHDs and software to be stored (rom_sets.py), and the rows made of them."""
import io
import zipfile
import zlib

import py7zr
import pytest

import database_build
import rom_database
import software_browser
from rom_sets import RomFolders

PARENT, CLONE, BIOS, DEVICE = b'parent file', b'clone file', b'bios file', b'device file'


def crc(data):
    return f'{zlib.crc32(data):08x}'


def rom(name, data, extra=''):
    return f'<rom name="{name}" size="{len(data)}" crc="{crc(data)}" {extra}/>'


BIOS_SETS = '<biosset name="euro" description="Europe"/><biosset name="japan" description="Japan"/>'
LISTXML = f'''<mame build="0.289 (mame0289)">
<machine name="neobios" isbios="yes"><description>BIOS</description>
  {BIOS_SETS}{rom('sp-e.rom', BIOS, 'bios="euro"')}{rom('sp-j.rom', b'japan', 'bios="japan"')}</machine>
<machine name="game" romof="neobios"><description>Game</description>{BIOS_SETS}{rom('game.1', PARENT)}
  {rom('sp-e.rom', BIOS, 'bios="euro" merge="sp-e.rom"')}</machine>
<machine name="gamea" cloneof="game" romof="game"><description>Game A</description>
  {BIOS_SETS}{rom('game.1', PARENT, 'merge="game.1"')}{rom('gamea.2', CLONE)}<rom name="bad.3" size="4" status="nodump"/>
  {rom('sp-e.rom', BIOS, 'bios="euro" merge="sp-e.rom"')}</machine>
<machine name="chip" isdevice="yes" runnable="no"><description>Chip</description>{rom('chip.bin', DEVICE)}</machine>
<machine name="board"><description>Board</description>{rom('board.1', b'board')}<device_ref name="chip"/></machine>
<machine name="boarda" cloneof="board" romof="board"><description>Board A</description>
  {rom('board.1', b'board', 'merge="board.1"')}<device_ref name="chip"/></machine>
<machine name="disk"><description>Disk</description><disk name="disk" sha1="1"/></machine>
<machine name="diska" cloneof="disk" romof="disk"><description>Disk A</description>
  <disk name="disk" merge="disk" sha1="1"/></machine>
<machine name="pong"><description>Pong</description></machine>
<machine name="comp"><description>Computer</description>{rom('comp.rom', b'comp')}
  <device type="cassette"><instance name="cassette" briefname="cass"/><extension name="tap"/><extension name="rom"/></device>
  <softwarelist name="comp_cass"/><softwarelist name="comp_flop"/></machine>
</mame>'''

SOFTWARE = f'''<softwarelists><softwarelist name="comp_cass" description="Tapes">
<software name="jet"><description>Jet</description><part name="cass"><dataarea>{rom('jet.tap', b'jet')}
  <rom size="4" loadflag="continue"/></dataarea></part></software>
<software name="jeta" cloneof="jet"><description>Jet A</description><part name="cass"><dataarea>
  {rom('jeta.tap', b'jet a')}</dataarea></part></software>
<software name="cd"><description>CD</description><part name="cdrom"><diskarea><disk name="cd one" sha1="1"/></diskarea>
  </part></software>
</softwarelist></softwarelists>'''


def write(path, files):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == '.zip':
        with zipfile.ZipFile(path, 'w') as archive:
            for name, data in files.items():
                archive.writestr(name, data)
    elif path.suffix == '.7z':
        with py7zr.SevenZipFile(path, 'w') as archive:
            for name, data in files.items():
                archive.writestr(data, name)
    else:
        for name, data in files.items():
            path.mkdir(exist_ok=True)
            (path / name).write_bytes(data)


@pytest.fixture(scope='module')
def machines():
    return rom_database.parse_machines(io.BytesIO(LISTXML.encode()))[0]


def available(machines, *folders):
    return RomFolders([str(folder) for folder in folders]).available(machines)


def test_what_is_kept_of_a_machine(machines):
    by_name = {m.name: m for m in machines}
    assert by_name['chip'].is_device and not by_name['board'].is_device
    assert by_name['board'].devices == ('chip',)
    assert by_name['gamea'].romof == 'game'
    assert [(r.name, r.required) for r in by_name['gamea'].roms] == [
        ('game.1', True), ('gamea.2', True), ('bad.3', False), ('sp-e.rom', True)]
    # No BIOS is marked as the default: MAME uses the first
    assert [r.required for r in by_name['neobios'].roms] == [True, False]
    assert by_name['disk'].disks == ('disk',) and by_name['comp'].extensions == ('tap', 'rom')


# Pong needs no files, so it is always there
@pytest.mark.parametrize('sets, expected', [
    ({'gamea.zip': {'x': b''}}, {'gamea'}),                                    # an archive of its own always counts
    ({'gamea.7z': {'gamea.2': CLONE}}, {'gamea'}),
    ({'gamea': {'gamea.2': CLONE}}, {'gamea'}),
    ({'game.zip': {'game.1': PARENT}}, {'game'}),                              # split set: the clone isn't there
    ({'game.zip': {'game.1': PARENT, 'gamea.2': CLONE, 'sp-e.rom': BIOS}}, {'game', 'gamea'}),        # merged
    ({'game.zip': {'game.1': PARENT, 'gamea.2': CLONE}}, {'game'}),                                   # no BIOS
    ({'game.zip': {'game.1': PARENT, 'gamea/gamea.2': CLONE, 'sp-e.rom': BIOS}}, {'game', 'gamea'}),  # in a subfolder
    ({'game.zip': {'game.1': PARENT, 'renamed': CLONE, 'sp-e.rom': BIOS}}, {'game', 'gamea'}),        # found by CRC
    ({'game.7z': {'game.1': PARENT, 'gamea.2': CLONE, 'sp-e.rom': BIOS}}, {'game', 'gamea'}),
    ({'game': {'game.1': PARENT, 'gamea.2': CLONE, 'sp-e.rom': BIOS}}, {'game', 'gamea'}),
    ({'game.zip': {'game.1': PARENT, 'gamea.2': CLONE}, 'neobios.zip': {'sp-e.rom': BIOS}},
     {'game', 'gamea', 'neobios'}),                                            # the BIOS is in its own set
    ({'game.zip': {'game.1': PARENT, 'gamea.2': b'other'}, 'neobios.zip': {'sp-e.rom': BIOS}}, {'game', 'neobios'}),
    ({'game': {'game.1': PARENT, 'renamed': CLONE, 'sp-e.rom': BIOS}}, {'game'}),    # loose files need their name
    ({'game': {'game.1': PARENT}, 'more/game': {'gamea.2': CLONE}}, {'game'}),       # not below a ROM folder
    ({'gamea': {'readme.txt': b'x'}}, set()),
    ({'nes': {'game.zip': b'x'}}, set()),                                      # a software list, not a set
    ({'board.zip': {'board.1': b'board'}}, {'board'}),                         # its clone also needs the device
    ({'board.zip': {'board.1': b'board'}, 'chip.zip': {'chip.bin': DEVICE}}, {'board', 'boarda'}),
    ({'board.zip': {'board.1': b'board', 'chip.bin': DEVICE}}, {'board', 'boarda'}),
    ({'disk': {'disk.chd': b'x'}}, {'disk', 'diska'}),
    ({'disk.zip': {'disk.chd': b'x'}}, {'disk'}),                              # MAME needs CHDs loose
    ({'game.zip': b'not a zip'}, {'game'}),
])
def test_every_way_to_store_a_set(tmp_path, machines, sets, expected):
    for name, files in sets.items():
        if isinstance(files, bytes):
            (tmp_path / name).write_bytes(files)
        else:
            write(tmp_path / name, files)
    assert available(machines, tmp_path) == expected | {'pong'}


def test_files_can_be_spread_over_the_rom_folders(tmp_path, machines):
    write(tmp_path / 'a' / 'game.zip', {'game.1': PARENT})
    write(tmp_path / 'b' / 'game.zip', {'gamea.2': CLONE, 'sp-e.rom': BIOS})
    assert available(machines, tmp_path / 'a', tmp_path / 'b', tmp_path / 'missing') == {'game', 'gamea', 'pong'}


# --------------------------------------------------------------------------------------------------- software
@pytest.fixture(scope='module')
def software():
    return database_build.parse_software_files(io.BytesIO(SOFTWARE.encode()))


def programs(machines, software, folder):
    """{program: (short name, list, container)} of the computer."""
    machine = next(m for m in machines if m.name == 'comp')
    finder = database_build.ProgramFinder(rom_database._scan_system_folders([str(folder)]), software,
                                          RomFolders([str(folder)]).hidden_programs(software))
    rows = finder.rows(database_build.RomEntry('Computer', 'comp'), machine)
    assert all(len(row) == rom_database.ROW_LENGTH for row in rows)
    assert len({row[2] for row in rows}) == len(rows)
    return {row[2]: (row[8], row[12], bool(row[13])) for row in rows}


def test_software_files(software):
    details = software['comp_cass']
    assert details.files == {'jet.tap': 'jet', 'jeta.tap': 'jeta', 'cd one.chd': 'cd'}
    assert [(i.name, i.parent, len(i.roms), i.disks) for i in details.items] == [
        ('jet', '', 1, ()), ('jeta', 'jet', 1, ()), ('cd', '', 0, ('cd one',))]


@pytest.mark.parametrize('sets, expected', [
    ({'comp_cass': {'jet.tap': b'jet', 'mine.tap': b'x'}},                     # loose files
     {'jet.tap': ('jet', 'comp_cass', False), 'mine.tap': ('', '', False)}),
    ({'comp_cass/jet': {'jet.tap': b'jet'}}, {'jet.tap': ('jet', 'comp_cass', False)}),
    ({'comp_cass/jet.zip': {'jet.tap': b'jet'}}, {'jet.zip': ('jet', 'comp_cass', False)}),
    ({'comp_cass/jet.zip': {'jet.tap': b'jet', 'jeta.tap': b'jet a'}},         # the clone in its parent's archive
     {'jet.zip': ('jet', 'comp_cass', False), 'jeta': ('jeta', 'comp_cass', True)}),
    ({'comp_cass.zip': {'jet/jet.tap': b'jet', 'jeta/jeta.tap': b'jet a'}},    # the whole list in one archive
     {'jet': ('jet', 'comp_cass', True), 'jeta': ('jeta', 'comp_cass', True)}),
    ({'jet.zip': {'jet.tap': b'jet'}}, {'jet': ('jet', 'comp_cass', True)}),   # directly in the ROM folder
    ({'comp_cass/cd': {'cd one.chd': b'x'}}, {'cd one.chd': ('cd', 'comp_cass', False)}),
    ({'comp': {'comp.rom': b'comp', 'mine.tap': b'x', 'jet.tap': b'jet', 'notes.txt': b'x'}},     # the system's folder
     {'mine.tap': ('', '', False), 'jet.tap': ('jet', 'comp_cass', False)}),
])
def test_every_way_to_store_software(tmp_path, machines, software, sets, expected):
    for name, files in sets.items():
        write(tmp_path / name, files) if '/' not in name or name.endswith('.zip') else \
            ((tmp_path / name).mkdir(parents=True), write(tmp_path / name, files))
    assert programs(machines, software, tmp_path) == expected


def test_same_file_name_in_two_places(tmp_path, machines, software):
    """A copy is one program.  A different file has its folder in front, and the first keeps its name (its favorite,
    rating and runs are kept under it)."""
    write(tmp_path / 'comp_cass', {'copy.tap': b'same', 'other.tap': b'one'})
    write(tmp_path / 'comp_flop', {'copy.tap': b'same', 'other.tap': b'different'})
    assert set(programs(machines, software, tmp_path)) == {'copy.tap', 'other.tap', 'comp_flop/other.tap'}


def test_available_machines_uses_the_saved_machine_list(tmp_path, machines):
    roms, data = tmp_path / 'roms', tmp_path / 'data'
    data.mkdir()
    write(roms / 'game.zip', {'game.1': PARENT, 'gamea.2': CLONE, 'sp-e.rom': BIOS})
    assert rom_database.available_machines([str(roms)], str(data)) == {'game'}          # No list yet
    rom_database.save_machine_cache(str(data / rom_database.MACHINE_CACHE_NAME), '0.289', machines)
    assert rom_database.available_machines([str(roms)], str(data)) == {'game', 'gamea', 'pong'}
    # Only the ROM sets, not the devices, for the lists of names and what changed in MAME
    _version, listed = rom_database.load_any_machine_cache(str(data / rom_database.MACHINE_CACHE_NAME))
    assert 'chip' not in {m.name for m in listed} and len(listed) == len(machines) - 1


def test_build_makes_the_whole_list(tmp_path, monkeypatch, machines, software):
    roms, data = tmp_path / 'roms', tmp_path / 'data'
    data.mkdir()
    write(roms / 'game.zip', {'game.1': PARENT, 'gamea.2': CLONE, 'sp-e.rom': BIOS})
    write(roms / 'comp.zip', {'comp.rom': b'comp'})
    write(roms / 'comp_cass', {'jet.tap': b'jet'})
    rom_database.save_machine_cache(str(data / rom_database.MACHINE_CACHE_NAME), '0.289', machines)
    rom_database.save_software_cache(str(data / rom_database.SOFTWARE_CACHE_NAME), '0.289', software)
    assert rom_database.load_software_cache(str(data / rom_database.SOFTWARE_CACHE_NAME), '0.289') == software
    result = rom_database.build(rom_database.BuildSettings(
        mame_exe='', mame_version='0.289', data_dir=str(data), rom_folders=[str(roms)],
        systems_folders=[str(roms)], systems_support=True, category_dict={'game': 'Maze'}))
    rows = {(row[1], row[2]): row for row in result.mylist}
    assert result.clones_added == 1 and result.system_rom_names == {'comp'}
    assert {key for key, row in rows.items() if row[3] == '1'} == {
        ('game', ''), ('gamea', ''), ('pong', ''), ('comp', ''), ('comp', 'jet.tap')}
    assert rows['gamea', ''][7] == 'Maze'                   # A clone in its parent's set has its category
    assert ('chip', '') not in rows and result.available_roms == 5


def test_software_browser_adds_files_that_are_in_no_list(machines, software):
    lists = [software_browser.software_lists.SoftwareList('comp_cass', 'Tapes', [
        software_browser.software_lists.Software('jet', 'Jet', '1983', '', 'yes')])]
    base = ['Computer', 'comp', '', '1', '0', '0', '0', '', '', '', '', '', '', '']
    listed, mine, other = list(base), list(base), list(base)
    listed[2], listed[8], listed[9], listed[12] = 'jet.tap', 'jet', 'comp', 'comp_cass'
    mine[2], mine[9] = 'My Game (1985).tap', 'comp_cass'
    other[1], other[2] = 'nes', 'x.nes'
    rows = [base, listed, mine, other]
    by_list, _by_name = software_browser.owned_software(rows, 'comp')
    assert by_list == {('comp_cass', 'jet'): listed}        # By the list, not the folder it is in
    assert [(row, item.description, item_list.name) for row, item, item_list in
            software_browser.unlisted_software(rows, 'comp', lists)] == [(mine, 'My Game (1985)', 'comp_cass')]
