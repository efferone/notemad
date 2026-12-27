"""Property tests for session loading.

The loader is deliberately forgiving: anything it cannot understand is dropped
or replaced with a default, and it never raises. That makes round-trip identity
the wrong property, because load() legitimately changes what it was given. What
does hold is that every session it returns satisfies the same set of invariants,
whatever it was fed, and that a second pass changes nothing further.
"""

import json
import math
import os
import tempfile
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from notemad.storage import session

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# Values that turn up in a JSON file where a number or a string belongs.
junk = (
    st.none()
    | st.booleans()
    | st.integers()
    | st.floats(allow_nan=True, allow_infinity=True)
    | st.text(max_size=20)
    | st.lists(st.integers(), max_size=3)
    | st.dictionaries(st.text(max_size=5), st.integers(), max_size=3)
)

# A few short names beside the real thing, so that tabs clash with each other and
# the active tab is sometimes one that exists.
ids = st.sampled_from(["a", "b", "c", "d"]) | st.uuids().map(str)

# Ids that must never survive: path separators, traversal, nulls.
unsafe_ids = st.sampled_from(
    [
        "../escape",
        "../../etc/passwd",
        "sub/dir",
        "back\\slash",
        "null\x00byte",
        "",
        ".",
        "..",
    ]
)

# Python's json reads and writes NaN and Infinity, and floats() alone hardly ever
# comes up with them.
numbers = st.floats() | st.sampled_from([math.nan, math.inf, -math.inf])
paths = st.sampled_from(["/tmp/notes.txt", "/etc/hosts", "/tmp/caf\udce9.txt"])
impossible_paths = st.sampled_from(["/tmp/\ud800.txt", "/tmp/nul\x00.txt"])
titles = st.text(max_size=30) | st.sampled_from(["caf\udce9.txt", "\ud800"])
panes = st.integers(min_value=0, max_value=session.PANE_COUNT - 1)
languages = st.sampled_from(["python3", "c-sharp", "plain", "\ud800", "a\x00b", ""])


def mostly(good, bad):
    """Good seven times in eight.

    An entry is only kept if several fields are good at once. With an even
    chance of junk in each, hardly any tab reaches the code being tested.
    """
    return st.integers(min_value=0, max_value=7).flatmap(
        lambda roll: bad if roll == 0 else good
    )


@st.composite
def tab_dicts(draw):
    """A tab entry: mostly plausible, occasionally junk in any given field."""
    return {
        "id": draw(mostly(ids, unsafe_ids | junk)),
        "kind": draw(mostly(st.sampled_from(session.VALID_KINDS), junk)),
        "path": draw(mostly(paths, impossible_paths | st.text(max_size=30) | junk)),
        "title": draw(mostly(titles, junk)),
        "cursor_offset": draw(st.integers(min_value=-1000, max_value=10000) | junk),
        "scroll_offset": draw(mostly(numbers, junk)),
        "has_draft": draw(st.booleans() | junk),
        "external_mtime": draw(mostly(numbers, junk)),
        "pane": draw(mostly(panes, st.integers(min_value=-5, max_value=5) | junk)),
        "last_viewed": draw(mostly(numbers, junk)),
        "language": draw(mostly(languages, junk)),
    }


@st.composite
def session_dicts(draw):
    """A session file that gets past the version check, so the parser runs.

    Random JSON is nearly useless here: load() rejects anything whose version is
    not SCHEMA_VERSION and returns a default, so the interesting code is never
    reached. Pinning the version is what makes these tests exercise the parser.
    """
    return {
        "version": session.SCHEMA_VERSION,
        "active_tab": draw(mostly(ids, junk)),
        "active_tabs": draw(mostly(st.lists(mostly(ids, junk), max_size=4), junk)),
        "window": draw(
            st.fixed_dictionaries(
                {
                    "width": st.integers(min_value=-100, max_value=100_000) | junk,
                    "height": st.integers(min_value=-100, max_value=100_000) | junk,
                    "maximized": st.booleans() | junk,
                }
            )
            | junk
        ),
        "split": draw(
            mostly(
                st.fixed_dictionaries(
                    {
                        "enabled": mostly(st.booleans(), junk),
                        "position": numbers | junk,
                    }
                ),
                junk,
            )
        ),
        "tabs": draw(mostly(st.lists(tab_dicts(), max_size=6), junk)),
    }


# ---------------------------------------------------------------------------
# Invariants
# ---------------------------------------------------------------------------


def assert_invariants(state: session.SessionState) -> None:
    """Everything that must be true of a session, however it was loaded."""
    assert isinstance(state, session.SessionState)

    ids_present = [tab.id for tab in state.tabs]
    assert len(ids_present) == len(set(ids_present)), "duplicate tab ids survived"

    for tab in state.tabs:
        assert isinstance(tab.id, str) and tab.id
        assert tab.kind in session.VALID_KINDS
        assert 0 <= tab.pane < session.PANE_COUNT
        # GTK raises on a title that cannot be encoded, and no window opens.
        assert isinstance(tab.title, str)
        tab.title.encode()
        assert isinstance(tab.cursor_offset, int) and tab.cursor_offset >= 0
        assert math.isfinite(tab.scroll_offset)
        assert math.isfinite(tab.last_viewed) and tab.last_viewed >= 0.0
        if tab.language is not None:
            assert tab.language and tab.language.isascii()
            assert tab.language.isprintable()
        if tab.kind == session.KIND_FILE:
            assert tab.path, "a file tab with no path is unusable"
            assert b"\0" not in os.fsencode(tab.path)
        else:
            assert tab.path is None, "a scratch note must not carry a path"
        if tab.external_mtime is not None:
            assert math.isfinite(tab.external_mtime)

    window = state.window
    assert session.MIN_WIDTH <= window.width <= session.MAX_WIDTH
    assert session.MIN_HEIGHT <= window.height <= session.MAX_HEIGHT
    assert isinstance(window.maximized, bool)

    assert session.MIN_SPLIT <= state.split.position <= session.MAX_SPLIT
    assert isinstance(state.split.enabled, bool)
    if state.split.enabled:
        assert any(tab.pane == 1 for tab in state.tabs), (
            "a split with an empty second pane leaves half the window unusable"
        )
    else:
        assert all(tab.pane == 0 for tab in state.tabs), "a tab nobody can see"

    if state.tabs:
        assert state.active_tab in ids_present
    else:
        assert state.active_tab is None

    assert len(state.active_tabs) == session.PANE_COUNT
    for pane, chosen in enumerate(state.active_tabs):
        in_pane = [tab.id for tab in state.tabs if tab.pane == pane]
        if chosen is None:
            assert not in_pane, "a pane with tabs in it must have one in front"
        else:
            assert chosen in in_pane


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(payload=session_dicts())
def test_invariants_hold_for_any_session_file(payload, tmp_path):
    target = tmp_path / "session.json"
    target.write_text(json.dumps(payload), encoding="utf-8")
    assert_invariants(session.load(target))


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(raw=st.binary(max_size=400))
def test_load_never_raises_on_arbitrary_bytes(raw, tmp_path):
    target = tmp_path / "session.json"
    target.write_bytes(raw)
    assert_invariants(session.load(target))


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(text=st.text(max_size=400))
def test_load_never_raises_on_arbitrary_text(text, tmp_path):
    target = tmp_path / "session.json"
    target.write_text(text, encoding="utf-8")
    assert_invariants(session.load(target))


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(payload=session_dicts())
def test_normalisation_is_idempotent(payload, tmp_path):
    """A second save and load must change nothing.

    If it does, the loader is still rewriting state it has already accepted,
    which means the session drifts a little on every restart.
    """
    target = tmp_path / "session.json"
    target.write_text(json.dumps(payload), encoding="utf-8")

    once = session.load(target)
    session.save(once, target)
    twice = session.load(target)

    assert session.to_dict(once) == session.to_dict(twice)


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(payload=session_dicts())
def test_saved_sessions_survive_a_round_trip(payload, tmp_path):
    """Whatever load() accepts, save() must be able to write and read back."""
    target = tmp_path / "session.json"
    target.write_text(json.dumps(payload), encoding="utf-8")

    original = session.load(target)
    session.save(original, target)
    assert_invariants(session.load(target))


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(bad_id=unsafe_ids)
def test_unsafe_ids_never_survive(bad_id, tmp_path):
    """Regression net: a tab id becomes a filename, so it must not escape."""
    target = tmp_path / "session.json"
    target.write_text(
        json.dumps(
            {
                "version": session.SCHEMA_VERSION,
                "tabs": [{"id": bad_id, "kind": session.KIND_SCRATCH}],
            }
        ),
        encoding="utf-8",
    )
    assert session.load(target).tabs == []


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    width=st.floats(allow_nan=True, allow_infinity=True) | st.integers(),
    height=st.floats(allow_nan=True, allow_infinity=True) | st.integers(),
)
def test_geometry_is_always_a_window_that_can_open(width, height, tmp_path):
    target = tmp_path / "session.json"
    target.write_text(
        json.dumps(
            {
                "version": session.SCHEMA_VERSION,
                "tabs": [],
                "window": {"width": width, "height": height},
            }
        ),
        encoding="utf-8",
    )
    assert_invariants(session.load(target))


@given(version=junk)
def test_an_unrecognised_version_is_backed_up_not_lost(version):
    # Counts the backups in the directory, so every example needs an empty one.
    # tmp_path is function scoped and would carry the previous example's copies.
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "session.json"
        target.write_text(
            json.dumps({"version": version, "tabs": []}), encoding="utf-8"
        )

        state = session.load(target)
        assert_invariants(state)

        if version != session.SCHEMA_VERSION:
            backups = list(Path(directory).glob("session.json.*.bak"))
            assert backups, "an unreadable session was discarded without a copy"


@settings(max_examples=25)
@given(payloads=st.lists(session_dicts(), min_size=2, max_size=4))
def test_repeated_bad_loads_keep_every_backup(payloads):
    """Each failed load must keep its own copy.

    The stamp in _backup() has one-second resolution, so two failures inside the
    same second write to the same name and the earlier copy is lost. A crash
    loop is exactly when that happens and exactly when the backup matters.
    """
    # The count only means anything in a directory this example owns.
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "session.json"
        for index, payload in enumerate(payloads):
            payload["version"] = f"not-a-version-{index}"
            target.write_text(json.dumps(payload), encoding="utf-8")
            session.load(target)

        backups = list(Path(directory).glob("session.json.*.bak"))
        assert len(backups) == len(payloads)
