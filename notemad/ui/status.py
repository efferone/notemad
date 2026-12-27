"""The strip along the bottom: the cursor, the archive and the language."""

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("GtkSource", "5")

from gi.repository import Gdk, GLib, Gtk, GtkSource

from .. import languages
from ..sizes import human_size
from ..storage import archive

CHOOSER_WIDTH = 260
CHOOSER_HEIGHT = 320

# How many idle turns to wait for the list to be given a size before giving up
# on scrolling it to the right place.
SCROLL_ATTEMPTS = 10


class LanguageChooser(Gtk.Popover):
    """Every language there is, narrowed down as you type."""

    def __init__(
        self,
        chosen_language: Callable[[], str | None],
        on_chosen: Callable[[str | None], None],
    ) -> None:
        super().__init__()
        self._chosen_language = chosen_language
        self._on_chosen = on_chosen
        self._rows: list[_LanguageRow] = []

        self.search = Gtk.SearchEntry(placeholder_text="Search languages")
        # Not search-changed, which waits for a pause and so would let Enter
        # take the answer to what was typed before it.
        self.search.connect("changed", self._on_search_changed)
        self.search.connect("activate", self._on_search_activated)
        self.search.connect("stop-search", lambda *_: self.popdown())

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_search_key)
        self.search.add_controller(keys)

        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.list.add_css_class("navigation-sidebar")
        self.list.set_filter_func(lambda row: row.rank is not None)
        self.list.set_sort_func(_compare_rows)
        self.list.connect("row-activated", lambda _, row: self._choose(row))

        # Fixed rather than natural: the list is 160 rows tall if it is let.
        self.scroller = Gtk.ScrolledWindow(
            child=self.list,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            min_content_height=CHOOSER_HEIGHT,
            max_content_height=CHOOSER_HEIGHT,
        )

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_size_request(CHOOSER_WIDTH, -1)
        box.append(self.search)
        box.append(self.scroller)
        self.set_child(box)

        self.connect("show", self._on_show)

    def _on_show(self, popover: Gtk.Popover) -> None:
        # Left until it is wanted, since reading every language is not free.
        if not self._rows:
            self._rows = [
                _LanguageRow(position, choice)
                for position, choice in enumerate(languages.choices())
            ]
            for row in self._rows:
                self.list.append(row)

        self.search.set_text("")
        self.search.grab_focus()

        chosen = self._chosen_language()
        current = next((row for row in self._rows if row.choice.id == chosen), None)
        self._select(current)

    def _shown_rows(self) -> list["_LanguageRow"]:
        shown = [row for row in self._rows if row.rank is not None]
        return sorted(shown, key=lambda row: (row.rank, row.position))

    def _select(self, row: "_LanguageRow | None") -> None:
        self.list.select_row(row)
        if row is not None:
            GLib.idle_add(self._scroll_to, row, 0)

    def _scroll_to(self, row: Gtk.ListBoxRow, attempt: int) -> bool:
        """Bring a row into view, which selecting it does not do."""
        adjustment = self.scroller.get_vadjustment()
        page = adjustment.get_page_size()
        found, bounds = row.compute_bounds(self.list)

        if found and page > 0 and bounds.size.height > 0:
            middle = bounds.origin.y - (page - bounds.size.height) / 2
            adjustment.set_value(middle)
        elif attempt < SCROLL_ATTEMPTS:
            GLib.idle_add(self._scroll_to, row, attempt + 1)
        return GLib.SOURCE_REMOVE

    def _choose(self, row: "_LanguageRow") -> None:
        self.popdown()
        self._on_chosen(row.choice.id)

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        query = entry.get_text().strip().lower()
        for row in self._rows:
            row.rank = row.choice.rank(query) if query else 0
        self.list.invalidate_filter()
        self.list.invalidate_sort()

        shown = self._shown_rows()
        self._select(shown[0] if shown else None)

    def _on_search_activated(self, entry: Gtk.SearchEntry) -> None:
        row = self.list.get_selected_row()
        if row is not None:
            self._choose(row)

    def _on_search_key(
        self, controller: Gtk.EventControllerKey, keyval: int, keycode: int, state
    ) -> bool:
        """Move the selection with the arrow keys while the search has focus."""
        if keyval not in (Gdk.KEY_Up, Gdk.KEY_Down):
            return Gdk.EVENT_PROPAGATE

        shown = self._shown_rows()
        selected = self.list.get_selected_row()
        position = shown.index(selected) if selected in shown else -1
        position += 1 if keyval == Gdk.KEY_Down else -1
        if 0 <= position < len(shown):
            self._select(shown[position])
        return Gdk.EVENT_STOP


class _LanguageRow(Gtk.ListBoxRow):
    def __init__(self, position: int, choice: languages.Choice) -> None:
        super().__init__(child=Gtk.Label(label=choice.name, xalign=0))
        self.position = position
        self.choice = choice
        self.rank: int | None = 0


def _compare_rows(one: _LanguageRow, two: _LanguageRow) -> int:
    first = (one.rank or 0, one.position)
    second = (two.rank or 0, two.position)
    return (first > second) - (first < second)


class StatusBar(Gtk.Box):
    def __init__(
        self,
        on_archive_clicked: Callable[[], None],
        chosen_language: Callable[[], str | None],
        on_language_chosen: Callable[[str | None], None],
        on_chooser_closed: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL)
        self.add_css_class("statusbar")

        self.position = Gtk.Label(xalign=0, hexpand=True)
        self.position.add_css_class("dim-label")

        # The archive is the one part of Notemad's storage that only grows, and
        # the only part the user can delete from, so it is the figure worth
        # having in front of them.
        self.archive_button = Gtk.Button()
        self.archive_button.add_css_class("flat")
        self.archive_button.add_css_class("archive-usage")
        self.archive_button.connect("clicked", lambda *_: on_archive_clicked())

        chooser = LanguageChooser(chosen_language, on_language_chosen)
        # GTK leaves the keyboard on the button, where typing goes nowhere.
        chooser.connect("closed", lambda *_: GLib.idle_add(on_chooser_closed))
        self.language_button = Gtk.MenuButton(popover=chooser)
        # A popover takes its side from the button that owns it, and ignores
        # set_position. There is nothing below this one but desktop.
        self.language_button.set_direction(Gtk.ArrowType.UP)
        self.language_button.add_css_class("flat")
        self.language_button.set_halign(Gtk.Align.END)
        self.language_button.set_hexpand(True)

        self.append(self.position)
        self.append(self.archive_button)
        # Expanding like the position does, so the archive figure sits in the
        # middle of the strip rather than up against the edge.
        self.append(self.language_button)

    def update(
        self,
        line: int,
        column: int,
        language: GtkSource.Language | None,
        chosen_language: str | None,
    ) -> None:
        self.position.set_text(f"Ln {line}, Col {column}")
        self.language_button.set_label(languages.name_of(language))
        self.language_button.set_tooltip_text(
            "Worked out from the name or the first line. Click to choose another."
            if chosen_language is None
            else "Chosen by you. Pick Automatic to go back to guessing."
        )

    def choose_language(self) -> None:
        self.language_button.popup()

    def set_archive(self, usage: archive.Usage, warn_at: int) -> None:
        """Show what the archive is taking up, and say when it is a lot.

        Hidden entirely while the archive is empty: a note nobody has closed yet
        is not something to put a figure on.
        """
        self.archive_button.set_visible(usage.count > 0)
        if not usage.count:
            return

        over = bool(warn_at) and usage.total >= warn_at
        size = human_size(usage.total)
        notes = "note" if usage.count == 1 else "notes"

        self.archive_button.set_label(
            f"Archive {size} - click to review" if over else f"Archive {size}"
        )
        # Named rather than merely coloured, since a figure appearing in a status
        # bar means nothing on its own.
        tooltip = (
            f"{usage.count} closed {notes} kept in the archive, taking {size}. "
            "Click to look through them, recover one, or clear out the old ones."
        )
        if over:
            tooltip += (
                f"\n\nThis is past the {human_size(warn_at)} you asked to be warned at."
            )
        self.archive_button.set_tooltip_text(tooltip)

        if over:
            self.archive_button.add_css_class("archive-over")
        else:
            self.archive_button.remove_css_class("archive-over")
