from notemad import languages
from notemad.storage import notes
from notemad.storage.session import TabState
from notemad.tab import (
    AUTOSAVE_DELAY_MS,
    LARGE_BUFFER_CHARS,
    MAX_AUTOSAVE_DELAY_MS,
    Tab,
    autosave_delay,
)


def test_a_normal_note_is_written_out_promptly():
    assert autosave_delay(0) == AUTOSAVE_DELAY_MS
    assert autosave_delay(10_000) == AUTOSAVE_DELAY_MS
    assert autosave_delay(LARGE_BUFFER_CHARS) == AUTOSAVE_DELAY_MS


def test_a_large_buffer_is_written_out_less_often():
    assert autosave_delay(LARGE_BUFFER_CHARS * 4) == AUTOSAVE_DELAY_MS * 4
    assert autosave_delay(LARGE_BUFFER_CHARS * 1000) == MAX_AUTOSAVE_DELAY_MS


def test_a_failed_write_is_reported_rather_than_raised(xdg_home, monkeypatch):
    """A note that cannot be written out has to say so, not fail silently."""

    def refuse(note_id, text):
        raise OSError(28, "No space left on device")

    told = []
    tab = Tab.new_scratch("Note 1")
    tab.on_save_failed = told.append
    # Patched after the tab exists, so it is the autosave that meets the full
    # disk rather than the note being created.
    monkeypatch.setattr(notes, "write_note", refuse)
    tab.buffer.set_text("something worth keeping")
    tab.flush()

    assert told == ["Note 1"]


def test_a_new_tab_counts_as_looked_at(xdg_home):
    tab = Tab.new_scratch("Note 1")

    assert tab.last_viewed > 0


def test_restoring_a_tab_is_not_looking_at_it(xdg_home):
    """Ten tabs come back on every launch. Only the one in front was seen."""
    tab = Tab.from_state(
        TabState(id="abc", title="Note 1", last_viewed=1_600_000_000.0)
    )

    assert tab.last_viewed == 1_600_000_000.0

    tab.viewed()
    assert tab.last_viewed > 1_600_000_000.0


def language_of(tab):
    language = tab.buffer.get_language()
    return language.get_id() if language is not None else None


def test_the_language_follows_the_text_the_title_and_the_file(xdg_home, tmp_path):
    tab = Tab.new_scratch("Note 1")
    assert language_of(tab) is None

    tab.buffer.set_text("#!/bin/bash\necho hello\n")
    tab.flush()
    assert language_of(tab) == "sh"

    tab.title = "todo.md"
    tab.refresh_language()
    assert language_of(tab) == "markdown"

    tab.save_to(tmp_path / "report.py")
    assert language_of(tab) == "python3"
    # Guessed again on every launch, so there is nothing to remember.
    assert tab.state().language is None


def test_a_chosen_language_outlasts_every_guess(xdg_home, tmp_path):
    path = tmp_path / "report.py"
    tab = Tab.new_file(path, "print('hello')\n")

    for choice, applied in (("yaml", "yaml"), (languages.PLAIN, None)):
        tab.choose_language(choice)
        tab.buffer.set_text("#!/bin/bash\n")
        tab.flush()
        tab.save_to(path)
        restored = Tab.from_state(tab.state())
        restored.text = tab.text

        assert language_of(tab) == language_of(restored) == applied
        assert restored.chosen_language == choice

    tab.choose_language(None)
    assert language_of(tab) == "python3"


def test_a_language_from_another_machine_is_kept_but_not_used(xdg_home):
    tab = Tab.from_state(TabState(id="abc", title="report.py", language="klingon"))
    tab.text = "print('hello')\n"

    assert language_of(tab) == "python3"
    assert tab.state().language == "klingon"
