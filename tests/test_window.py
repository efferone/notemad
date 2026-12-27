"""The whole window, for what only goes wrong once GTK is handed the result."""

import json
import os

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")

from gi.repository import Adw, Gtk

from notemad.storage import archive, notes, paths, search, session
from notemad.ui.archive import _EntryRow, _origin_of
from notemad.window import NotemadWindow


def titles_in(window):
    return [tab.title for tab in window.tabs.values()]


def test_a_file_name_that_is_not_utf8_opens_saves_and_comes_back(xdg_home, tmp_path):
    Adw.init()
    path = tmp_path / os.fsdecode(b"caf\xe9.txt")
    path.write_text("before\n", encoding="utf-8")

    window = NotemadWindow()
    window.new_scratch_tab()
    window.open_path(path)
    window.new_scratch_tab()
    window.save_session()

    reopened = NotemadWindow()
    reopened.restore(session.load())
    assert titles_in(reopened) == ["Note 1", "caf\ufffd.txt", "Note 2"]

    tab = reopened._tab_for_path(path)
    tab.buffer.set_text("after\n")
    reopened._write(tab, path)
    assert path.read_text(encoding="utf-8") == "after\n"

    tab.buffer.set_text("never saved\n")
    tab.flush()
    reopened._archive(tab)
    entry = archive.entries()[0]
    assert _EntryRow(entry).get_title() == "caf\ufffd.txt"
    assert "caf\ufffd.txt" in _origin_of(entry)


def test_a_session_already_holding_such_a_name_opens(xdg_home, tmp_path):
    """Which is what 0.1.1 left behind, along with every tab after it."""
    Adw.init()
    good = tmp_path / os.fsdecode(b"caf\xe9.txt")
    good.write_text("text", encoding="utf-8")
    entries = [
        {"id": "a", "kind": "file", "path": str(good), "title": good.name},
        # Not something any file could be called, so there is no tab to bring back.
        {"id": "b", "kind": "file", "path": "/tmp/\ud800", "title": "\ud800"},
        {"id": "c", "kind": "file", "path": "/tmp/nul\0", "title": "nul"},
        {"id": "d", "kind": "scratch", "title": "\ud800"},
    ]
    paths.ensure_dir(paths.state_home())
    paths.session_file().write_text(json.dumps({"version": 1, "tabs": entries}))
    notes.write_note("d", "")

    window = NotemadWindow()
    window.restore(session.load())

    assert titles_in(window) == ["caf\ufffd.txt", "\ufffd"]


def pick(window, query):
    """Open the list, type something and press Enter."""
    chooser = window.status_bar.language_button.get_popover()
    chooser.emit("show")
    chooser.search.set_text(query)
    chooser.search.emit("activate")


def test_a_language_picked_from_the_list_is_there_after_a_restart(xdg_home):
    Adw.init()
    window = NotemadWindow()
    tab = window.new_scratch_tab()
    label = window.status_bar.language_button.get_label
    assert label() == "Plain Text"

    tab.buffer.set_text("#!/bin/bash\n")
    tab.flush()
    assert label() == "Shell"

    # Agreeing with the guess is still a choice, and has to be written down.
    for query, stored in (("bash", "sh"), ("plain", "plain"), ("yaml", "yaml")):
        pick(window, query)
        assert session.load().tabs[0].language == stored

    reopened = NotemadWindow()
    reopened.restore(session.load())
    assert reopened.status_bar.language_button.get_label() == "YAML"

    pick(reopened, "automatic")
    assert reopened.status_bar.language_button.get_label() == "Shell"
    assert session.load().tabs[0].language is None

    pick(reopened, "klingon")
    assert session.load().tabs[0].language is None


def test_a_chosen_language_comes_back_out_of_the_archive(xdg_home, tmp_path):
    Adw.init()
    window = NotemadWindow()
    label = window.status_bar.language_button.get_label
    path = tmp_path / "report.py"
    path.write_text("needle = 1\n", encoding="utf-8")

    def close_with(tab, query):
        if query is not None:
            pick(window, query)
        tab.buffer.set_text("needle = 2\n")
        window.close_active_tab()

    close_with(window.new_scratch_tab(), "yaml")
    window.open_path(path)
    close_with(window.active_tab(), "plain")
    window.open_path(path)
    close_with(window.active_tab(), None)

    # Newest first. The last was never chosen, so its name decides again.
    recovered = []
    for entry in archive.entries():
        window.recover_note(entry, archive.read(entry.id))
        recovered.append(label())
    assert recovered == ["Python", "Plain Text", "YAML"]

    # Opened from a search it is the same note, so it is the same language.
    closed = next(entry for entry in archive.entries() if entry.language == "yaml")
    results = search.search("needle", include_archive=True)
    result = next(result for result in results if result.id == closed.id)
    window.open_search_result(result, 0, "needle")
    assert label() == "YAML"


def test_the_pane_that_was_active_is_active_again(xdg_home):
    Adw.init()
    window = NotemadWindow()
    left = window.new_scratch_tab()
    window.set_split(True)
    right = window.active_tab()

    for active in (left, right):
        window._select(active)
        window.save_session()
        reopened = NotemadWindow()
        reopened.restore(session.load())
        assert reopened.active_tab().id == active.id


def labels_in(widget):
    if isinstance(widget, Gtk.Label):
        yield widget.get_text()
    child = widget.get_first_child()
    while child is not None:
        yield from labels_in(child)
        child = child.get_next_sibling()


def test_a_message_shows_a_name_exactly_as_it_is(xdg_home):
    Adw.init()
    for name in ("R&D", "<b>bold</b>", "caf\udce9"):
        window = NotemadWindow()
        window._on_save_failed(name)
        shown = name.replace("\udce9", "\ufffd")
        expected = f"Could not save {shown}. Check the disk has room"
        assert expected in list(labels_in(window.toasts))
