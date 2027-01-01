"""A plan is every file change a command will make, computed and checked before anything is written."""

import codecs
import os
from dataclasses import dataclass, field
from pathlib import Path

from tools.scaffold.codegen import check_python
from tools.scaffold.errors import ScaffoldError


@dataclass(frozen=True)
class Update:
    old: str
    new: str
    added: list[str]  # human-readable summary of the added lines
    newline: str  # line ending of the existing file, kept as is
    encoding: str  # "utf-8-sig" when the existing file starts with a BOM (kept), else "utf-8"


@dataclass
class Plan:
    root: Path
    creates: dict[str, str] = field(default_factory=dict)  # posix path relative to root -> content
    updates: dict[str, Update] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)  # notes about edits that were not needed

    def read(self, path: str) -> str:
        """Current text of ``path``, including edits already planned for it."""
        if path in self.updates:
            return self.updates[path].new
        return read_text(self.root / path)[0]

    def create(self, path: str, content: str) -> None:
        if (self.root / path).exists():
            raise ScaffoldError(f"{path} already exists; the generator never overwrites files")
        self.creates[path] = content

    def update(self, path: str, new: str, added: list[str]) -> None:
        if path.endswith(".py"):
            check_python(path, new)
        if path in self.updates:
            previous = self.updates[path]
            self.updates[path] = Update(previous.old, new, previous.added + added, previous.newline, previous.encoding)
        else:
            old, newline, encoding = read_text(self.root / path)
            self.updates[path] = Update(old, new, added, newline, encoding)


class ApplyError(Exception):
    """Writing failed part way. Everything was undone except ``leftovers`` (one description per item)."""

    def __init__(self, cause: BaseException, leftovers: list[str]) -> None:
        super().__init__(f"{type(cause).__name__}: {cause}")
        self.leftovers = leftovers


def read_text(path: Path) -> tuple[str, str, str]:
    """Text with ``\\n`` line endings and no BOM, plus the file's own line ending and encoding."""
    raw = path.read_bytes()
    encoding = "utf-8-sig" if raw.startswith(codecs.BOM_UTF8) else "utf-8"
    data = raw.decode(encoding)
    return data.replace("\r\n", "\n"), "\r\n" if "\r\n" in data else "\n", encoding


def apply(plan: Plan) -> None:
    """Write the plan.

    Problems found before the first write raise ScaffoldError (nothing written). A failure while
    writing undoes every change it can and raises ApplyError listing what it could not undo.
    """
    for path, update in plan.updates.items():
        if read_text(plan.root / path)[0] != update.old:
            raise ScaffoldError(f"{path} changed while the generator was running; run it again")
    _check_writable(plan)

    created_files: list[Path] = []
    created_dirs: list[Path] = []
    edited: list[tuple[str, Update]] = []
    try:
        for path, content in plan.creates.items():
            target = plan.root / path
            for directory in [parent for parent in reversed(target.parents) if not parent.exists()]:
                directory.mkdir()
                created_dirs.append(directory)
            with target.open("x", encoding="utf-8", newline="\n") as handle:  # "x": never overwrite
                created_files.append(target)
                handle.write(content)
        for path, update in plan.updates.items():
            edited.append((path, update))
            (plan.root / path).write_text(update.new, encoding=update.encoding, newline=update.newline)
    except BaseException as error:
        raise ApplyError(error, _undo(plan.root, created_files, created_dirs, edited)) from error


def _check_writable(plan: Plan) -> None:
    for path in plan.updates:
        if not os.access(plan.root / path, os.W_OK):
            raise ScaffoldError(f"{path} is not writable; nothing was written")
    for path in plan.creates:
        parent = (plan.root / path).parent
        while not parent.exists():
            parent = parent.parent
        if not os.access(parent, os.W_OK | os.X_OK):
            location = parent.relative_to(plan.root).as_posix()
            raise ScaffoldError(f"cannot create files in {location}/ (not writable); nothing was written")


def _undo(
    root: Path, created_files: list[Path], created_dirs: list[Path], edited: list[tuple[str, Update]]
) -> list[str]:
    """Remove created files and directories, then restore edited files. Each step is independent."""
    leftovers: list[str] = []
    kept: list[str] = []
    for target in reversed(created_files):
        relative = target.relative_to(root).as_posix()
        try:
            target.unlink(missing_ok=True)
        except OSError as error:
            kept.append(relative)
            leftovers.append(f"{relative} (created; could not remove it: {error})")
    for directory in reversed(created_dirs):
        relative = directory.relative_to(root).as_posix()
        try:
            directory.rmdir()
        except OSError as error:
            if not any(path.startswith(relative + "/") for path in kept):
                kept.append(relative + "/")
                leftovers.append(f"{relative}/ (created; could not remove it: {error})")
    for path, update in reversed(edited):
        target = root / path
        try:
            if read_text(target)[0] == update.old:
                continue  # the write never happened
            target.write_text(update.old, encoding=update.encoding, newline=update.newline)
        except (OSError, UnicodeError) as error:
            leftovers.append(f"{path} (edited; could not restore it: {error})")
    return leftovers
