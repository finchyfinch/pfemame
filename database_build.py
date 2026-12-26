#!/usr/bin/env python3

"""
The rows of the ROM database: a ROM set, and for a system each of its programs.

This module has no wxPython dependency - it runs in a worker thread.
"""

import os
import subprocess
import xml.etree.ElementTree as ET
from collections import namedtuple
from dataclasses import dataclass, astuple

from mame_paths import ARCHIVE_EXTENSIONS, NO_CONSOLE, mame_working_dir
from rom_sets import SoftwareItem, fold, is_needed, rom_file


@dataclass
class RomEntry:
    rom_name: str  # [0]
    rom_file_name: str  # [1]
    # [2] A program's file name.  A second program with the same file name has its folder in front ('spectrum_flop/
    # Game.dsk').  A title inside an archive has its short name.
    system_file_name: str = ''
    rom_exists_flag: str = '0'  # [3]
    rom_rating: str = '0'  # [4]
    number_of_runs: str = '0'  # [5]
    favorite_flag: str = '0'  # [6]
    rom_category: str = ''  # [7]
    system_short_name: str = ''  # [8]
    system_programs_folder: str = ''  # [9]
    year: str = ''  # [10]
    manufacturer: str = ''  # [11]
    software_list: str = ''  # [12] The software list the short name is in
    # [13] For a title that isn't a file of its own: the archive (or folder) it is in, below the ROM folder
    container: str = ''

    def to_list(self):
        return list(astuple(self))


# What pfeMAME keeps of a software list.  files = {file name in lower case: software short name}, items = SoftwareItem
SoftwareFiles = namedtuple('SoftwareFiles', 'files items')

# A folder below a ROM folder.  name = its first folder below the ROM folder (kept in the database), relative = its
# whole path below the ROM folder with '/' between the folders
MediaFolder = namedtuple('MediaFolder', 'path files name relative')


def get_software_lookup(path_mame_exe: str, needed_lists: set[str] | None = None) -> dict[str, SoftwareFiles]:
    """
    Every software list in ONE ``mame -listsoftware`` call: {list name: SoftwareFiles}.

    When the HASH xml files are absent (e.g. a default Linux MAME install) the command produces no software, so this
    returns an empty mapping and short names are simply left blank.

    :param needed_lists: If given, the result is trimmed to just these list names to save memory.
    The output (hundreds of MB for all software lists) is streamed through an XML parser rather than read into memory.
    """
    cmd = [path_mame_exe, '-listsoftware', '-nodtd']
    try:
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   cwd=mame_working_dir(path_mame_exe), **NO_CONSOLE)
    except OSError:
        return {}

    try:
        return parse_software_files(process.stdout, needed_lists)
    finally:
        if process.poll() is None:
            process.kill()
        process.stdout.close()
        process.wait()


def parse_software_files(stream, needed_lists: set[str] | None = None) -> dict[str, SoftwareFiles]:
    """Parse -listsoftware output (a binary file object)."""
    lookup: dict[str, SoftwareFiles] = {}
    current = None
    try:
        for event, element in ET.iterparse(stream, events=('start', 'end')):
            if event == 'start':
                if element.tag == 'softwarelist':
                    list_name = element.get('name', '').lower()
                    current = (lookup.setdefault(list_name, SoftwareFiles({}, []))
                               if needed_lists is None or list_name in needed_lists else None)
                continue
            if element.tag == 'software':
                if current is not None:
                    _add_software(current, element)
                element.clear()
            elif element.tag == 'softwarelist':
                element.clear()
    except ET.ParseError:
        pass        # Keep whatever was read before the output went wrong
    return lookup


def _add_software(details: SoftwareFiles, element) -> None:
    short_name = element.get('name', '').lower()
    roms, disks = [], []
    for rom in element.iter('rom'):
        if rom.get('name'):             # Nameless <rom>s are continuations of the one before
            details.files[rom.get('name').lower()] = short_name
            if is_needed(rom):
                roms.append(rom_file(rom))
    for disk in element.iter('disk'):
        if disk.get('name'):
            details.files[f"{disk.get('name').lower()}.chd"] = short_name
            if is_needed(disk):
                disks.append(disk.get('name'))
    details.items.append(SoftwareItem(short_name, element.get('cloneof', '').lower(), tuple(roms), tuple(disks)))


def short_name_for(details: SoftwareFiles | None, names: set[str], file_name: str) -> str:
    """
    The short name of the software a file belongs to, or ''.  An archive is named after the software itself.

    :param names: the short names in the list
    """
    if details is None:
        return ''
    lower = file_name.lower()
    found = details.files.get(lower, '')
    if not found and lower.endswith(ARCHIVE_EXTENSIONS):
        stem = os.path.splitext(lower)[0]
        found = stem if stem in names else ''
    return found


class ProgramFinder:
    """Finds the programs of each system in the folders below the ROM folders."""

    def __init__(self, folders: dict[str, list[MediaFolder]], software: dict[str, SoftwareFiles], hidden: dict):
        """
        :param folders:  {folder name in lower case: folders with that name, or in a folder with that name}
        :param software: {software list: SoftwareFiles}
        :param hidden:   {software list: titles inside archives} - rom_sets.RomFolders.hidden_programs
        """
        self.folders = folders
        self.software = software
        self.hidden = hidden
        self.names = {name: {item.name for item in details.items} for name, details in software.items()}
        self._sizes: dict[str, int] = {}

    def short_name(self, list_name: str, file_name: str) -> str:
        return short_name_for(self.software.get(list_name), self.names.get(list_name, set()), file_name)

    def _size(self, path: str) -> int:
        if path not in self._sizes:
            try:
                self._sizes[path] = os.path.getsize(path)
            except OSError:
                self._sizes[path] = -1
        return self._sizes[path]

    def rows(self, system: RomEntry, machine) -> list[list[str]]:
        """
        A row for each program of the system.

        :param system:  the system's own entry (its name and category are copied)
        :param machine: its rom_database.Machine
        """
        results: list[list[str]] = []
        seen: set[tuple[str, str]] = set()          # The same file reached through two lists is one program
        by_name: dict[str, list[str]] = {}
        titles: set[tuple[str, str]] = set()
        used: set[str] = set()                      # Each row's program is its key in favorites.dat etc.

        def add(program: str, short_name: str, list_name: str, folder: str, container: str = '') -> None:
            used.add(program)
            results.append(RomEntry(rom_name=system.rom_name, rom_file_name=system.rom_file_name,
                                    system_file_name=program, rom_category=system.rom_category,
                                    system_short_name=short_name, system_programs_folder=folder,
                                    software_list=list_name if short_name else '', container=container).to_list())

        def add_file(folder: MediaFolder, file_name: str, short_name: str, list_name: str) -> None:
            path = os.path.join(folder.path, file_name)
            others = by_name.setdefault(fold(file_name), [])
            program = file_name
            if others:
                # A copy in another folder is nothing new, but a different file with that name is
                if any(self._size(other) == self._size(path) for other in others):
                    return
                program = f'{folder.relative}/{file_name}'
            others.append(path)
            add(program, short_name, list_name, folder.name)

        for list_name in machine.softwarelists:
            for folder in self.folders.get(list_name, ()):
                for file_name in folder.files:
                    if (folder.relative, fold(file_name)) in seen:
                        continue
                    seen.add((folder.relative, fold(file_name)))
                    short_name = self.short_name(list_name, file_name)
                    if short_name:
                        titles.add((list_name, short_name))
                    add_file(folder, file_name, short_name, list_name)

        # A folder named after the system can hold its programs beside its ROM files
        rom_names = {rom.name.lower() for rom in machine.roms}
        for folder in self.folders.get(machine.name, ()):
            for file_name in folder.files:
                extension = os.path.splitext(file_name)[1].lower().lstrip('.')
                if (extension not in machine.extensions or file_name.lower() in rom_names
                        or (folder.relative, fold(file_name)) in seen):
                    continue
                seen.add((folder.relative, fold(file_name)))
                found = ((name, self.short_name(name, file_name)) for name in machine.softwarelists)
                list_name, short_name = next((pair for pair in found if pair[1]), ('', ''))
                add_file(folder, file_name, short_name, list_name)

        for list_name in machine.softwarelists:
            for title in self.hidden.get(list_name, ()):
                if (list_name, title.name) not in titles:
                    program = title.name if title.name not in used else f'{list_name}/{title.name}'
                    add(program, title.name, list_name, list_name, title.container)

        return sorted(results, key=lambda row: row[2].lower())
