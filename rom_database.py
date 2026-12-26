#!/usr/bin/env python3

# ----------------------------------------------------------------------------------------------------------------------
# rom_database.py

"""
Builds the ROMs database (the 'mylist' rows shown in the ROM list).

Previously the whole of `mame -listxml` (about 330 MB for MAME 0.289) was kept as xmlcache.dat, read into memory as
~7 million lines on every rebuild and scanned twice with string splitting, all on the GUI thread with wx.Yield()
loops and an optional multiprocessing pool.

Now:
  * `mame -listxml` is streamed straight into xml.etree.iterparse, so it is never held in memory as a whole, and only
    the fields pfeMAME uses are kept (name, description, year, manufacturer, clone-of, software lists, whether it
    has loadable media, and the files each machine needs).
  * That compact list is cached in machines.cache (a few MB) keyed on the MAME version.
  * The build is a plain function with no GUI code, so pfemame.py runs it in a background thread and the window
    stays responsive.  Progress is reported through a callback.

This module has no wxPython dependency, so it can be tested on its own.
"""

import os
import pickle
import subprocess
import time
import xml.etree.ElementTree as ET
from collections import namedtuple
from dataclasses import dataclass, field

import database_build
from mame_paths import NO_CONSOLE, mame_working_dir
from rom_sets import RomFile, RomFolders, SoftwareItem, is_needed, rom_file

# mylist row layout (see pfemame.py)
INDEX_ROM_NAME = 0
INDEX_ROM_FILE_NAME = 1
INDEX_SYSTEM_PROGRAM_FILE_NAME = 2
INDEX_EXISTS = 3
INDEX_CATEGORY = 7
INDEX_SYSTEM_SHORT_NAME = 8
INDEX_SYSTEM_FOLDER_NAME = 9
INDEX_SOFTWARE_LIST = 12
INDEX_CONTAINER = 13
ROW_LENGTH = 14                             # Of these, the ROM list shows the first 12 (see rom_grid.py)

MACHINE_CACHE_NAME = 'machines.cache'
# 2 = also stores the driver status (for 'now working' reports), 3 = also devices and the files of every machine
MACHINE_CACHE_FORMAT = 3
SOFTWARE_CACHE_NAME = 'software.cache'
SOFTWARE_CACHE_FORMAT = 2                   # 2 = also stores the files of each title
LEGACY_XML_CACHE_NAME = 'xmlcache.dat'      # The old raw -listxml cache (no longer used)
DATABASE_NAME = 'mylist.db'
DATABASE_FORMAT = 3                         # 2 = also stores system_rom_names, 3 = software list and container

# status = MAME's driver status: 'good', 'imperfect' or 'preliminary' ('' if unknown - older caches)
# N_() marks a string for translation without translating it here (gettext's 'noop' convention) - the text is
# translated where it is displayed.  tools/create_language_files.py collects both _() and N_() strings.
def N_(text: str) -> str:
    return text


# roms = the files it needs (rom_sets.RomFile), disks = its CHDs (names without extension), extensions = those of the
# files it can load, without the dot.  Devices are only kept for their files - they are not in the ROM list.
Machine = namedtuple('Machine', 'name description year manufacturer cloneof softwarelists has_media roms status '
                                'romof is_device devices disks extensions',
                     defaults=('', '', False, (), (), ()))


class BuildCancelled(Exception):
    pass


# ----------------------------------------------------------------------------------------------------------------------
# Reading MAME's machine list

def _machine_from_element(element) -> Machine:
    # MAME uses the first BIOS if none is marked as the default.  The files of the others are not needed.
    bios_names = [bios.get('name') for bios in element.findall('biosset')]
    bios = next((b.get('name') for b in element.findall('biosset') if b.get('default') == 'yes'),
                bios_names[0] if bios_names else None)
    driver = element.find('driver')
    return Machine(name=element.get('name', ''),
                   description=element.findtext('description', ''),
                   year=element.findtext('year', ''),
                   manufacturer=element.findtext('manufacturer', ''),
                   cloneof=element.get('cloneof', ''),
                   softwarelists=tuple(sl.get('name', '').lower() for sl in element.findall('softwarelist')),
                   has_media=element.find('.//instance') is not None,
                   roms=tuple(rom_file(rom, rom.get('bios') in (None, bios)) for rom in element.findall('rom')),
                   status=driver.get('status', '') if driver is not None else '',
                   romof=element.get('romof', ''),
                   is_device=element.get('isdevice') == 'yes',
                   devices=tuple(device.get('name', '') for device in element.findall('device_ref')),
                   disks=tuple(disk.get('name', '') for disk in element.findall('disk') if is_needed(disk)),
                   extensions=tuple(dict.fromkeys(e.get('name', '').lower() for e in element.iter('extension'))))


def parse_machines(stream, progress=None, cancel=None) -> tuple[list[Machine], str]:
    """
    Parse a -listxml stream (file object opened in binary mode) incrementally.
    Returns (machines, mame_version).  Devices are included (see Machine.is_device).
    """
    machines: list[Machine] = []
    version = ''
    root = None
    complete = False
    for event, element in ET.iterparse(stream, events=('start', 'end')):
        if event == 'start':
            if root is None:
                root = element
                version = (element.get('build') or '').split(' ')[0]
            continue
        if element.tag == 'machine':
            machines.append(_machine_from_element(element))
            if progress and len(machines) % 500 == 0:
                progress(N_('Reading the MAME machine list ({:,} machines)'), len(machines), 0)
            if cancel is not None and cancel.is_set():
                raise BuildCancelled()
            root.clear()                    # Free each machine once it has been read
        elif element is root:
            complete = True
    if not complete:
        raise ValueError('The MAME machine list ended unexpectedly')
    return machines, version


def stream_machines_from_mame(mame_exe: str, progress=None, cancel=None) -> tuple[list[Machine], str]:
    """Run `mame -listxml` and parse its output as it arrives."""
    process = subprocess.Popen([mame_exe, '-listxml', '-nodtd'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               cwd=mame_working_dir(mame_exe), **NO_CONSOLE)
    try:
        machines, version = parse_machines(process.stdout, progress, cancel)
    finally:
        if process.poll() is None:
            process.kill()
        process.stdout.close()
        return_code = process.wait()
    if return_code not in (0, None) and not machines:
        raise RuntimeError(f'MAME -listxml failed (exit code {return_code})')
    return machines, version


def _same_version(a: str, b: str) -> bool:
    try:
        return [int(x) for x in a.split('.')] == [int(x) for x in b.split('.')]
    except ValueError:
        return a == b


def load_machine_cache(path: str, mame_version: str | None = None) -> list[Machine] | None:
    """
    The cached machine list with the devices, or None if missing, unreadable, an old format, or for another MAME
    version (None = whatever version it is for).
    """
    try:
        with open(path, 'rb') as handle:
            data = pickle.load(handle)
        if data.get('format') != MACHINE_CACHE_FORMAT:
            return None
        if mame_version is not None and not _same_version(data.get('mame_version', ''), mame_version):
            return None
        return [_machine_from_row(row) for row in data['machines']]
    except (OSError, pickle.UnpicklingError, EOFError, KeyError, TypeError, AttributeError, ValueError):
        return None


def _machine_from_row(row: tuple) -> Machine:
    machine = Machine(*row)
    return machine._replace(roms=tuple(RomFile(*rom) for rom in machine.roms)) if machine.roms else machine


def _machine_to_row(machine: Machine) -> tuple:
    """Plain tuples: much smaller and faster to pickle than named ones."""
    return tuple(machine._replace(roms=tuple(tuple(rom) for rom in machine.roms)))


def save_machine_cache(path: str, mame_version: str, machines: list[Machine]) -> None:
    temp = path + '.tmp'
    with open(temp, 'wb') as handle:
        pickle.dump({'format': MACHINE_CACHE_FORMAT, 'mame_version': mame_version,
                     'machines': [_machine_to_row(m) for m in machines]}, handle, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(temp, path)


def load_software_cache(path: str, mame_version: str) -> dict | None:
    """Cached {software list: database_build.SoftwareFiles} for this MAME version, or None."""
    try:
        with open(path, 'rb') as handle:
            data = pickle.load(handle)
        if data.get('format') != SOFTWARE_CACHE_FORMAT or not _same_version(data.get('mame_version', ''),
                                                                           mame_version):
            return None
        return {name: database_build.SoftwareFiles(
                    files, [SoftwareItem(item, parent, tuple(RomFile(*rom) for rom in roms), disks)
                            for item, parent, roms, disks in items])
                for name, (files, items) in data['lists'].items()}
    except (OSError, pickle.UnpicklingError, EOFError, KeyError, TypeError, AttributeError, ValueError):
        return None


def save_software_cache(path: str, mame_version: str, lookup: dict) -> None:
    temp = path + '.tmp'
    with open(temp, 'wb') as handle:
        lists = {name: (details.files, [(item.name, item.parent, tuple(tuple(rom) for rom in item.roms), item.disks)
                                        for item in details.items])
                 for name, details in lookup.items()}
        pickle.dump({'format': SOFTWARE_CACHE_FORMAT, 'mame_version': mame_version, 'lists': lists}, handle,
                    protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(temp, path)


@dataclass
class MameChanges:
    """What changed between the MAME version pfeMAME last saw and the new one."""
    old_version: str
    new_version: str
    added: list = field(default_factory=list)          # (name, description)
    removed: list = field(default_factory=list)        # (name, description)
    now_working: list = field(default_factory=list)    # (name, description, old status, new status)

    @property
    def summary(self) -> str:
        text = (f'MAME {self.old_version} -> {self.new_version}: {len(self.added):,} new machine(s), '
                f'{len(self.removed):,} removed')
        if self.now_working:
            text += f', {len(self.now_working):,} now working'
        return text


def load_any_machine_cache(path: str) -> tuple[str, list[Machine]] | None:
    """
    The cached machine list, without devices, whatever MAME version (or cache format) it is for:
    (mame_version, machines).  An older format has no files that can be used (see Machine).
    """
    try:
        with open(path, 'rb') as handle:
            data = pickle.load(handle)
        machines = (Machine(*row) for row in data['machines'])
        return data.get('mame_version', ''), [machine for machine in machines if not machine.is_device]
    except (OSError, pickle.UnpicklingError, EOFError, KeyError, TypeError, AttributeError, ValueError):
        return None


def compare_machines(old: list[Machine], new: list[Machine], old_version: str, new_version: str) -> MameChanges:
    old_by_name = {m.name: m for m in old}
    new_by_name = {m.name: m for m in new}
    changes = MameChanges(old_version, new_version)
    changes.added = sorted((m.name, m.description) for name, m in new_by_name.items() if name not in old_by_name)
    changes.removed = sorted((m.name, m.description) for name, m in old_by_name.items() if name not in new_by_name)
    changes.now_working = sorted(
        (name, m.description, old_by_name[name].status, m.status) for name, m in new_by_name.items()
        if name in old_by_name and old_by_name[name].status == 'preliminary' and m.status in ('good', 'imperfect'))
    return changes


def format_changes(changes: MameChanges) -> str:
    """A plain-text report of a MameChanges, for the report file / viewer."""
    lines = [changes.summary, '']
    for title, rows in (('NEW MACHINES', changes.added), ('NOW WORKING', changes.now_working),
                        ('REMOVED MACHINES', changes.removed)):
        lines.append(f'{title} ({len(rows):,})')
        lines.append('-' * 60)
        for row in rows:
            extra = f'   [{row[2]} -> {row[3]}]' if len(row) > 2 else ''
            lines.append(f'{row[0]:<20} {row[1]}{extra}')
        lines.append('')
    return '\n'.join(lines)


def get_machines(mame_exe: str, mame_version: str, data_dir: str, progress=None, cancel=None,
                 use_cache: bool = True) -> tuple[list[Machine], bool, MameChanges | None]:
    """
    Machine list from machines.cache if it matches this MAME version, otherwise from MAME (and cached).
    When the cache was for a different MAME version, also returns what changed between the two versions.
    """
    cache_path = os.path.join(data_dir, MACHINE_CACHE_NAME)
    if use_cache:
        cached = load_machine_cache(cache_path, mame_version)
        if cached:
            return cached, True, None
    previous = load_any_machine_cache(cache_path)
    if progress:
        progress(N_('Reading the MAME machine list'), 0, 0)
    machines, version = stream_machines_from_mame(mame_exe, progress, cancel)
    version = version or mame_version
    changes = None
    if previous and previous[1] and previous[0] and not _same_version(previous[0], version):
        changes = compare_machines(previous[1], [m for m in machines if not m.is_device], previous[0], version)
    save_machine_cache(cache_path, version, machines)
    # The old 330 MB raw XML cache is not used any more
    legacy = os.path.join(data_dir, LEGACY_XML_CACHE_NAME)
    if os.path.isfile(legacy):
        try:
            os.remove(legacy)
        except OSError:
            pass
    return machines, False, changes


# ----------------------------------------------------------------------------------------------------------------------
# Building the ROM list

@dataclass
class BuildSettings:
    mame_exe: str
    mame_version: str
    data_dir: str
    rom_folders: list[str]
    systems_folders: list[str]                       # The ROM folders, and MAME's folders for loose software
    systems_support: bool
    category_dict: dict
    alternate_engines: list = field(default_factory=list)
    use_machine_cache: bool = True


@dataclass
class BuildResult:
    mylist: list
    available_roms: int
    system_rom_names: set
    errors: list = field(default_factory=list)       # Per-ROM build errors (written to build_errors.txt)
    messages: list = field(default_factory=list)     # Things to tell the user
    clones_added: int = 0                            # Clones that are only there in their parent's set
    machines_from_cache: bool = False
    timings: dict = field(default_factory=dict)
    mame_changes: MameChanges | None = None           # Set when MAME was upgraded since the last build
    machine_info: dict = field(default_factory=dict)  # See machine_info()


def machine_info(machines: list[Machine]) -> dict:
    """
    {machine name: (parent, driver status)} for the machines that are clones or don't work perfectly - what the
    Hide clones / Working only filters and is:clone / is:working need.  Every other machine is a parent that works,
    so leaving them out keeps this small.
    """
    return {m.name: (m.cloneof, m.status) for m in machines
            if not m.is_device and (m.cloneof or m.status not in ('good', ''))}


def _scan_system_folders(systems_folders: list[str]) -> dict[str, list[database_build.MediaFolder]]:
    """
    Every folder below the systems (rompath) folders, by its own name and by the name of the folder it is in (both in
    lower case): a software list's programs can be in roms/<list> or in roms/<list>/<short name>.
    """
    found: dict[str, list[database_build.MediaFolder]] = {}
    scanned = set()
    for base_path in systems_folders:
        for root, _dirs, files in os.walk(base_path):
            if root == base_path or root in scanned:
                continue
            scanned.add(root)
            parts = os.path.relpath(root, base_path).split(os.sep)
            folder = database_build.MediaFolder(root, files, parts[0], '/'.join(parts))
            for key in {name.lower() for name in parts[-2:]}:
                found.setdefault(key, []).append(folder)
    return found


def _alternate_engine_rows(engines: list) -> tuple[list, list]:
    """Rows for non-MAME emulators that have their own ROM folder (see non_mame_emulators.xml)."""
    rows, messages = [], []
    try:
        previous_engine = ''
        for line in engines:
            engine, rom_folder, description, extensions = line[0], line[2], line[3], line[8].split()
            if rom_folder == 'Default' or previous_engine == engine:
                continue            # Don't do duplicates
            previous_engine = engine
            if not os.path.exists(rom_folder):
                continue
            added = 0
            for file_name in os.listdir(rom_folder):
                if os.path.splitext(file_name)[1].lower()[1:] in extensions:
                    rows.append([engine, engine, os.path.splitext(file_name)[0], '1', '0', '0', '0',
                                 description, '', '', '', '', '', ''])
                    added += 1
            messages.append(('log', f'Added {added} {engine} files to ROMs list'))
    except IndexError:
        messages.append(('error', 'There was a problem processing the non_mame_emulators.xml file.  There is '
                                  'likely an error in this file.  Please check it out.'))
    return rows, messages


def available_machines(rom_folders: list[str], data_dir: str) -> set[str]:
    """
    The machines whose files are in the rompath folders now (see rom_sets), using the machine list saved by the last
    build.  Without one: those with an archive or folder of their own.
    """
    folders = RomFolders(rom_folders)
    machines = load_machine_cache(os.path.join(data_dir, MACHINE_CACHE_NAME))
    return folders.available(machines) if machines else set(folders.sets)


def set_exists_flags(mylist: list, available: set[str]) -> int:
    """Flag every row whose ROM set is available.  Returns how many rows exist."""
    for row in mylist:
        if row[INDEX_ROM_FILE_NAME] in available:
            row[INDEX_EXISTS] = '1'
    return sum(1 for row in mylist if row[INDEX_EXISTS] == '1')


def build(settings: BuildSettings, progress=None, cancel=None) -> BuildResult:
    """
    Build the complete ROM list.  No GUI code - safe to run in a background thread.

    :param progress: progress(message_format, done, total) - total 0 means 'unknown'.  Called from this thread.
    :param cancel:   optional threading.Event; setting it raises BuildCancelled at the next checkpoint.
    """
    timings = {}
    started = time.monotonic()

    def lap(name):
        nonlocal started
        now = time.monotonic()
        timings[name] = round(now - started, 2)
        started = now

    machines, from_cache, mame_changes = get_machines(settings.mame_exe, settings.mame_version, settings.data_dir, progress,
                                        cancel, settings.use_machine_cache)
    lap('machine list')

    system_rom_names = {m.name for m in machines if not m.is_device and (m.softwarelists or m.has_media)}

    def check_cancel() -> None:
        if cancel is not None and cancel.is_set():
            raise BuildCancelled()

    # Find each system's programs by the names of the folders they are in
    if progress:
        progress(N_('Scanning system folders'), 0, 0)
    folders_by_name = _scan_system_folders(settings.systems_folders) if settings.systems_support else {}
    lap('system folders')

    # Software short names (for HASH-based launching) from ONE -listsoftware call, cached per MAME version
    needed_lists = {name for m in machines for name in m.softwarelists}
    software_lookup = {}
    if settings.systems_support and needed_lists:
        software_cache = os.path.join(settings.data_dir, SOFTWARE_CACHE_NAME)
        software_lookup = load_software_cache(software_cache, settings.mame_version) if settings.use_machine_cache \
            else None
        if software_lookup is None:
            if progress:
                progress(N_('Reading the software lists'), 0, 0)
            software_lookup = database_build.get_software_lookup(settings.mame_exe, needed_lists)
            save_software_cache(software_cache, settings.mame_version, software_lookup)
    lap('software lists')

    if progress:
        progress(N_('Checking which ROMs exist'), 0, 0)
    rom_folders = RomFolders(settings.rom_folders)
    available = rom_folders.available(machines, check_cancel)
    clones_added = sum(1 for m in machines if m.cloneof and m.name in available and m.name not in rom_folders.sets)
    lap('exists flags')
    finder = database_build.ProgramFinder(folders_by_name, software_lookup,
                                          rom_folders.hidden_programs(software_lookup, check_cancel))
    lap('programs in archives')

    mylist: list = []
    errors: list = []
    categories = settings.category_dict
    total = len(machines)
    for count, machine in enumerate(machines):
        if count % 2000 == 0:
            check_cancel()
            if progress:
                progress(N_('Building the ROM list'), count, total)
        if machine.is_device:
            continue
        exists = machine.name in available
        category = categories.get(machine.name)
        if category is None and exists:         # A clone in its parent's set is the same kind of game
            category = categories.get(machine.cloneof)
        entry = database_build.RomEntry(rom_name=machine.description, rom_file_name=machine.name,
                                        rom_category=category or 'Not Classified', year=machine.year,
                                        manufacturer=machine.manufacturer)
        mylist.append(entry.to_list())
        # Only add software if the system's own ROM set is there
        if settings.systems_support and exists and (machine.softwarelists or machine.has_media):
            mylist.extend(finder.rows(entry, machine))
    lap('rom rows')

    alternate_rows, messages = _alternate_engine_rows(settings.alternate_engines or [])
    mylist.extend(alternate_rows)

    available_roms = set_exists_flags(mylist, available)
    mylist.sort(key=lambda x: (x[INDEX_ROM_NAME].lower(), x[INDEX_ROM_NAME]))
    lap('sort')

    return BuildResult(mylist=mylist, available_roms=available_roms, system_rom_names=system_rom_names, errors=errors,
                       messages=messages, clones_added=clones_added, machines_from_cache=from_cache, timings=timings,
                       mame_changes=mame_changes, machine_info=machine_info(machines))


# ----------------------------------------------------------------------------------------------------------------------
# The saved database (mylist.db)

def save_database(path: str, mylist: list, system_rom_names: set, machine_info_dict: dict | None = None) -> None:
    import shelve
    with shelve.open(path, flag='n') as db:
        db['format'] = DATABASE_FORMAT
        db['mylist'] = mylist
        db['system_rom_names'] = sorted(system_rom_names)
        db['machine_info'] = machine_info_dict or {}


def load_machine_info(path: str, data_dir: str) -> dict:
    """
    The machine_info() saved with mylist.db.  A database saved before it was kept there (pfeMAME 3.11.1 and older)
    gets it from machines.cache instead, so no rebuild is needed.  {} if neither has it.
    """
    import shelve
    try:
        with shelve.open(path, flag='r') as db:
            if 'machine_info' in db:
                return db['machine_info']
    except Exception:           # dbm raises its own error types for a missing or damaged file
        pass
    cached = load_any_machine_cache(os.path.join(data_dir, MACHINE_CACHE_NAME))
    return machine_info(cached[1]) if cached else {}


def database_exists(path: str) -> bool:
    """
    True if a saved ROMs database is at `path`.  shelve / dbm may store it as one file or several (mylist.db,
    mylist.db.dat + .dir ...) depending on the platform, so ask dbm rather than checking a file name.
    """
    import dbm
    return dbm.whichdb(path) is not None


def load_database(path: str) -> tuple[list, set]:
    """
    (mylist, system_rom_names) from mylist.db.  Raises ValueError for a database written by an older pfeMAME, which
    didn't store system_rom_names (without them the Slots tab can't be offered) - the caller then rebuilds.
    """
    import shelve
    with shelve.open(path, flag='r') as db:
        if db.get('format') != DATABASE_FORMAT:
            raise ValueError('The ROMs database was written by an older version of pfeMAME')
        mylist = db.get('mylist', [])
        system_rom_names = set(db.get('system_rom_names', []))
    if mylist and len(mylist[0]) != ROW_LENGTH:
        raise ValueError('ROMs database columns count mismatch')
    return mylist, system_rom_names
