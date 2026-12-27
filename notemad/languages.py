"""Working out what language a note is written in."""

from dataclasses import dataclass
from pathlib import PurePath

import gi

gi.require_version("GtkSource", "5")

from gi.repository import Gio, GtkSource

# Stored when highlighting has been turned off by hand. Storing nothing means
# the language is still being guessed.
PLAIN = "plain"
PLAIN_NAME = "Plain Text"

# GtkSourceView calls this one "sh", which nobody writing Bash would look for.
NAMES = {"sh": "Shell"}

# Files with a well known name that neither GtkSourceView nor the mime database
# can place.
FILENAMES = {"PKGBUILD": "sh"}

# The only openings worth sniffing. The mime database will call "import the
# photos" Dart and "class of 2009" TypeScript, so prose is never put to it.
MARKERS = ("#!", "<?xml", "<!doctype html")

# How much of a note is read to look for one.
OPENING_CHARS = 200


def get(language_id: str | None) -> GtkSource.Language | None:
    """The language with this id, if the installed GtkSourceView has it."""
    if language_id is None:
        return None
    return GtkSource.LanguageManager.get_default().get_language(language_id)


def name_of(language: GtkSource.Language | None) -> str:
    if language is None:
        return PLAIN_NAME
    return NAMES.get(language.get_id(), language.get_name())


@dataclass(frozen=True)
class Choice:
    """One line in the list of languages to pick from."""

    id: str | None
    name: str
    keywords: str = ""

    def rank(self, query: str) -> int | None:
        """How well this answers a search, best first, or None if it does not."""
        name = self.name.lower()
        if name == query:
            return 0
        if name.startswith(query):
            return 1
        if query in name:
            return 2
        return 3 if query in self.keywords else None


def choices() -> list[Choice]:
    """Automatic, then plain text, then every language there is, by name."""
    manager = GtkSource.LanguageManager.get_default()
    found = []
    for language_id in manager.get_language_ids():
        language = manager.get_language(language_id)
        if language.get_hidden():
            continue
        # The file endings, so that "yml" and "bash" find something.
        keywords = " ".join([language_id, *(language.get_globs() or [])]).lower()
        found.append(Choice(language_id, name_of(language), keywords))

    found.sort(key=lambda choice: choice.name.lower())
    return [Choice(None, "Automatic"), Choice(PLAIN, PLAIN_NAME), *found]


def guess(filename: str, opening: str) -> GtkSource.Language | None:
    """Guess from a filename, or failing that from the first line."""
    return _from_filename(filename) or _from_opening(opening)


def opening_of(buffer: GtkSource.Buffer) -> str:
    """The start of a buffer, without copying the rest of it out of GTK."""
    end = buffer.get_iter_at_offset(OPENING_CHARS)
    return buffer.get_text(buffer.get_start_iter(), end, True)


def _from_filename(filename: str) -> GtkSource.Language | None:
    # GTK raises on a null byte, and on a name that is not valid UTF-8.
    if not filename or not filename.isprintable():
        return None

    if filename in FILENAMES:
        return get(FILENAMES[filename])

    # Otherwise a rotated log and a note called "v1.1" are both man pages.
    if PurePath(filename).suffix[1:].isdigit():
        return None

    manager = GtkSource.LanguageManager.get_default()
    language = manager.guess_language(filename, None)
    if language is not None:
        return language

    content_type, _ = Gio.content_type_guess(filename, None)
    return manager.guess_language(None, content_type)


def _from_opening(opening: str) -> GtkSource.Language | None:
    first_line = opening.partition("\n")[0]
    if not first_line.lower().startswith(MARKERS):
        return None

    sample = first_line.encode("utf-8", errors="replace")
    content_type, _ = Gio.content_type_guess(None, sample)
    return GtkSource.LanguageManager.get_default().guess_language(None, content_type)
