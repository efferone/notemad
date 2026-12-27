"""Working out what language a note is written in."""

from pathlib import PurePath

import gi

gi.require_version("GtkSource", "5")

from gi.repository import Gio, GtkSource

# Stored when highlighting has been turned off by hand. Storing nothing means
# the language is still being guessed.
PLAIN = "plain"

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
