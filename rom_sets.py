#!/usr/bin/env python3

# ----------------------------------------------------------------------------------------------------------------------
# rom_sets.py

"""
Which ROM sets and programs are there, by the rules MAME itself uses to look for files (checked against MAME 0.289).

  * MAME looks in every rompath folder for <set>.zip, <set>.7z and a folder <set> - for the set itself and then for the
    sets it is based on (its parent and its BIOS set).
  * In an archive the checksum is enough, whatever the file is called and whatever folder it is in there.
  * A loose file is found by its exact name, directly in the set's folder.
  * CHDs are only found loose, in the folder of the set or of a set it is based on.
  * Everything can be spread over several rompath folders, and be partly in archives and partly loose.
  * The files of the devices in a machine can be in the device's own set or in the machine's.

That covers split, merged and non-merged sets, and any mixture of them.  Archives are only opened when the answer
depends on what is in them, and only their list of contents is read.  Whether every file in a set is right is what
'Verify ROM' and 'Check All ROMs' (mame -verifyroms) are for.

This module has no wxPython dependency.
"""

import os
import sys
import zipfile
from collections import namedtuple

import py7zr

from mame_paths import ARCHIVE_EXTENSIONS

# A file MAME needs.  crc is a number (0 = MAME knows no checksum).  required is False for files that a set works
# without: optional ones, ones that were never dumped, and ones only for another BIOS than the standard one.
RomFile = namedtuple('RomFile', 'name size crc required', defaults=(0, 0, True))

# A piece of software in a software list, with the files it needs (RomFile) and its CHDs (names without extension)
SoftwareItem = namedtuple('SoftwareItem', 'name parent roms disks')

# A program that is not a file of its own: a title inside another archive, or a set directly in a rompath folder.
# container is where it is below the rompath folder, e.g. 'nes/smb.zip' or 'nes.zip'.
HiddenProgram = namedtuple('HiddenProgram', 'name container')

IGNORE_CASE = sys.platform in ('win32', 'darwin')


def fold(name: str) -> str:
    """File names differ by upper / lower case only where the operating system says so."""
    return name.lower() if IGNORE_CASE else name


def _number(text: str, base: int = 10) -> int:
    try:
        return int(text, 16 if text.lower().startswith('0x') else base)
    except (ValueError, AttributeError):
        return 0


def is_needed(element) -> bool:
    return element.get('status') != 'nodump' and element.get('optional') != 'yes'


def rom_file(element, required: bool = True) -> RomFile:
    """A <rom> element of MAME's -listxml or -listsoftware output."""
    return RomFile(element.get('name', ''), _number(element.get('size', '')), _number(element.get('crc', ''), 16),
                   required and is_needed(element))


class Part:
    """One archive or folder of a set.  It is only read if somebody asks what is in it."""

    def __init__(self, path: str, is_archive: bool):
        self.path = path
        self.is_archive = is_archive
        self._read = False
        self._checksums: set[int] = set()
        self._names: set[str] = set()           # Names in archives, for files MAME knows no checksum of
        self._loose: dict[str, int] = {}        # Loose files and their size

    def _load(self) -> None:
        if self._read:
            return
        self._read = True
        try:
            if not self.is_archive:
                with os.scandir(self.path) as entries:
                    self._loose = {fold(entry.name): entry.stat().st_size for entry in entries if entry.is_file()}
            elif self.path.lower().endswith('.7z'):
                with py7zr.SevenZipFile(self.path, 'r') as archive:
                    for info in archive.list():
                        if not info.is_directory:
                            self._add(info.filename, info.crc32)
            else:
                with zipfile.ZipFile(self.path) as archive:
                    for info in archive.infolist():
                        if not info.is_dir():
                            self._add(info.filename, info.CRC)
        except Exception:       # Not an archive, damaged, no permission...  py7zr raises many types of its own
            pass

    def _add(self, name: str, crc: int | None) -> None:
        if crc is not None:
            self._checksums.add(crc)
        self._names.add(name.replace('\\', '/').rsplit('/', 1)[-1].lower())

    def loose_files(self) -> dict[str, int]:
        self._load()
        return self._loose

    def has(self, rom: RomFile) -> bool:
        self._load()
        if rom.crc in self._checksums if rom.crc else rom.name.lower() in self._names:
            return True
        size = self._loose.get(fold(rom.name))
        return size is not None and (not rom.size or size == rom.size)

    def has_disk(self, name: str) -> bool:
        self._load()
        return fold(f'{name}.chd') in self._loose


def find_places(folders: list[str]) -> dict[str, list[Part]]:
    """{set name: its archives and folders} for everything directly in the folders."""
    found: dict[str, list[Part]] = {}
    for folder in folders:
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    lower = entry.name.lower()
                    # MAME asks for lower-case names: where case matters, PACMAN.ZIP is not found
                    if entry.name != lower and not IGNORE_CASE:
                        continue
                    if entry.is_dir():
                        found.setdefault(lower, []).append(Part(entry.path, False))
                    elif lower.endswith(ARCHIVE_EXTENSIONS):
                        found.setdefault(os.path.splitext(lower)[0], []).append(Part(entry.path, True))
        except OSError:
            continue
    return found


class RomFolders:
    """The rompath folders as they are now."""

    def __init__(self, folders: list[str]):
        self.folders = folders
        self.sets = find_places(folders)

    # ------------------------------------------------------------------------------------------------------------------
    def available(self, machines: list, check_cancel=None) -> set[str]:
        """
        The names of the machines that are there: those with an archive or folder of their own, those whose files are
        all in the sets they are based on, and those that need no files.

        :param machines:     every rom_database.Machine, including the devices
        :param check_cancel: called now and then - may raise to stop
        """
        by_name = {machine.name: machine for machine in machines}
        devices: dict[str, bool] = {}           # Many machines have the same devices
        found = set()
        for count, machine in enumerate(machines):
            if check_cancel is not None and count % 1000 == 0:
                check_cancel()
            if not machine.is_device and (self._has_own(machine) or self._is_complete(machine, by_name, devices)):
                found.add(machine.name)
        return found

    def _has_own(self, machine) -> bool:
        """
        Is there an archive or folder for this machine?  A folder only counts if it has one of the machine's files or
        a CHD - it can also hold programs for the machine (roms/spec128/*.tap), or be a software list (roms/nes/*.zip).
        """
        for part in self.sets.get(machine.name, ()):
            if part.is_archive:
                return True
            loose = part.loose_files()
            if any(fold(rom.name) in loose for rom in machine.roms) or any(n.lower().endswith('.chd') for n in loose):
                return True
        return False

    def _is_complete(self, machine, by_name: dict, devices: dict) -> bool:
        own_chain = _chain(machine, by_name)
        if not self._has_files(machine, own_chain):
            return False
        for device in _devices_with_files(machine, by_name):
            if device.name not in devices:
                devices[device.name] = self._has_files(device, _chain(device, by_name))
            if not devices[device.name] and not self._has_files(device, _chain(device, by_name) + own_chain):
                return False
        return True

    def _has_files(self, machine, chain: list[str]) -> bool:
        parts = [part for name in chain for part in self.sets.get(name, ())]
        return (all(any(part.has(rom) for part in parts) for rom in machine.roms if rom.required)
                and all(any(part.has_disk(disk) for part in parts) for disk in machine.disks))

    # ------------------------------------------------------------------------------------------------------------------
    def hidden_programs(self, software: dict, check_cancel=None) -> dict[str, list[HiddenProgram]]:
        """
        {software list: programs} for the titles that are in the archive of their parent, in one archive for the whole
        list, or directly in a rompath folder.  Titles with an archive or folder of their own in the list's folder are
        not included: those are found by looking through the folders.

        :param software: {software list: database_build.SoftwareFiles}
        """
        result = {}
        for list_name, details in software.items():
            if check_cancel is not None:
                check_cancel()
            own = find_places([os.path.join(folder, list_name) for folder in self.folders])
            whole = [(part, '') for part in self.sets.get(list_name, ()) if part.is_archive]
            found = []
            for item in details.items:
                if item.name in own or not (item.roms or item.disks):
                    continue
                places = [(part, f'{list_name}/') for part in own.get(item.parent, ())]
                places += whole
                places += [(part, '') for name in (item.name, item.parent) for part in self.sets.get(name, ())]
                where = _place_of(item, places) if places else None
                if where is not None:
                    part, folder = where
                    found.append(HiddenProgram(item.name, folder + os.path.basename(part.path)))
            if found:
                result[list_name] = found
        return result


def _place_of(item: SoftwareItem, places: list[tuple[Part, str]]) -> tuple[Part, str] | None:
    """The first place with a file of the title, if all of its files are in these places."""
    first = None
    for has, names in ((Part.has, item.roms), (Part.has_disk, item.disks)):
        for name in names:
            place = next((place for place in places if has(place[0], name)), None)
            if place is None:
                return None
            first = first or place
    return first


def _chain(machine, by_name: dict) -> list[str]:
    """The names of the sets a machine's files are looked for in, in MAME's order."""
    names = [machine.name]
    for name in names:                          # (grows while it is read)
        base = by_name.get(name)
        if base is not None:
            names.extend(n for n in dict.fromkeys((base.cloneof, base.romof)) if n and n not in names)
    return names


def _devices_with_files(machine, by_name: dict) -> list:
    """The devices in a machine, and the devices in those, that need files."""
    seen, found, pending = set(), [], list(machine.devices)
    while pending:
        name = pending.pop()
        device = by_name.get(name)
        if name in seen or device is None or not device.is_device:
            continue
        seen.add(name)
        pending.extend(device.devices)
        if device.disks or any(rom.required for rom in device.roms):
            found.append(device)
    return found
