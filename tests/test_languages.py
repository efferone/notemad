"""Guessing a language, which has to be right or say nothing."""

import pytest

from notemad import languages


def guess(filename, opening=""):
    language = languages.guess(filename, opening)
    return language.get_id() if language is not None else None


@pytest.mark.parametrize(
    ("filename", "opening", "expected"),
    [
        ("report.py", "", "python3"),
        ("sshd.service", "", "ini"),
        ("PKGBUILD", "", "sh"),
        # The name wins, since a shebang inside a document proves nothing.
        ("howto.md", "#!/bin/bash\n", "markdown"),
        ("backup", "#!/usr/bin/env bash\nset -e\n", "sh"),
        ("Note 1", "<!DOCTYPE html>\n<html>", "html"),
        ("Note 1", "<?xml version='1.0'?>", "xml"),
    ],
)
def test_a_name_or_a_first_line_that_says_so_is_believed(filename, opening, expected):
    assert guess(filename, opening) == expected


def test_ordinary_notes_are_left_plain():
    """Each of these is some language or other to the mime database."""
    for opening in (
        "import the photos from the camera\n",
        "class of 2009 reunion\n",
        "// ring the bank\n",
        "#! ring the bank\n",
    ):
        assert guess("Note 1", opening) is None, opening

    for filename in ("v1.1", "syslog.1", "notes.txt", "shopping", ""):
        assert guess(filename) is None, filename


def test_a_name_gtk_cannot_take_is_no_guess_rather_than_an_error():
    assert guess("\udcff.py") is None
    assert guess("nul\0.py") is None
