"""Textual TUI for browsing samples."""

import threading
from pathlib import Path
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import (
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    ListItem,
    ListView,
    Static,
)

from . import database


class AudioPlayer:
    """Simple audio player using sounddevice with resampling."""

    def __init__(self):
        self.is_playing = False
        self.current_file = None
        self._thread = None
        self._target_sr = 44100  # Standard sample rate
        self._lock = threading.Lock()
        self._stop_event = threading.Event()

    def play(self, filepath: str) -> bool:
        """Play an audio file. Returns True if playback started."""
        self.stop()

        try:
            import sounddevice as sd
        except ImportError:
            return False

        try:
            self._stop_event.clear()
            self.current_file = filepath

            def _play_thread():
                try:
                    # Use librosa for loading - handles resampling automatically
                    import librosa
                    import numpy as np

                    # Load and resample to target rate
                    data, sr = librosa.load(filepath, sr=self._target_sr, mono=False)

                    # Check if stop was requested during loading
                    if self._stop_event.is_set():
                        return

                    # librosa returns (channels, samples) for stereo, need (samples, channels)
                    if data.ndim == 1:
                        # Mono
                        pass
                    else:
                        # Stereo - transpose
                        data = data.T

                    # Ensure float32
                    data = data.astype(np.float32)

                    with self._lock:
                        if self._stop_event.is_set():
                            return
                        self.is_playing = True

                    sd.play(data, self._target_sr)
                    sd.wait()
                except Exception:
                    # Silently fail - file might be corrupt or unsupported
                    pass
                finally:
                    with self._lock:
                        if self.current_file == filepath:
                            self.is_playing = False
                            self.current_file = None

            self._thread = threading.Thread(target=_play_thread, daemon=True)
            self._thread.start()
            return True

        except Exception:
            return False

    def stop(self):
        """Stop current playback."""
        self._stop_event.set()
        with self._lock:
            self.current_file = None
            self.is_playing = False

        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass

        # Wait a tiny bit for audio device to release
        import time
        time.sleep(0.05)

    def toggle(self, filepath: str) -> bool:
        """Toggle playback. Returns True if now playing."""
        with self._lock:
            active = self.current_file == filepath
        if active:
            self.stop()
            return False
        else:
            return self.play(filepath)


class TagEditorModal(ModalScreen[tuple[list[str], list[str]] | None]):
    """Modal dialog for editing tags on one or more samples."""

    DEFAULT_CSS = """
    TagEditorModal {
        align: center middle;
    }

    TagEditorModal > Vertical {
        width: 54;
        height: auto;
        padding: 1 2;
        background: $surface;
        border: thick $primary;
    }

    TagEditorModal > Vertical > Label {
        margin-bottom: 1;
    }

    TagEditorModal > Vertical > .modal-title {
        text-style: bold;
    }

    TagEditorModal > Vertical > .modal-current {
        color: $text-muted;
        margin-bottom: 1;
    }

    TagEditorModal > Vertical > Input {
        margin-bottom: 1;
    }

    TagEditorModal > Vertical > .modal-hint {
        color: $text-muted;
        text-align: center;
        margin-top: 1;
    }
    """

    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False),
    ]

    def __init__(self, title: str, current_tags: list[str] | None = None) -> None:
        super().__init__()
        self._title = title
        self._current_tags = current_tags

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(f"Edit Tags: {self._title}", classes="modal-title")
            if self._current_tags is not None:
                current = ", ".join(self._current_tags) if self._current_tags else "(none)"
                yield Label(f"Current tags: {current}", classes="modal-current")
            yield Label("Add tags:")
            yield Input(placeholder="comma-separated tags to add", id="add-input")
            yield Label("Remove tags:")
            yield Input(placeholder="comma-separated tags to remove", id="remove-input")
            yield Static("Enter to apply · Escape to cancel", classes="modal-hint")

    def on_mount(self) -> None:
        self.query_one("#add-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        add_text = self.query_one("#add-input", Input).value.strip()
        remove_text = self.query_one("#remove-input", Input).value.strip()
        add = [t.strip() for t in add_text.split(",") if t.strip()] if add_text else []
        remove = [t.strip() for t in remove_text.split(",") if t.strip()] if remove_text else []
        if not add and not remove:
            self.dismiss(None)
        else:
            self.dismiss((add, remove))

    def action_cancel(self) -> None:
        self.dismiss(None)


class SampleBrowser(App):
    """Sample library browser."""

    CSS = """
    #main {
        layout: horizontal;
    }

    #sidebar {
        width: 24;
        border-right: solid $primary;
        padding: 0 1;
    }

    #sidebar-title {
        text-style: bold;
        padding: 1 0;
        color: $text;
    }

    #content {
        width: 1fr;
    }

    #filters {
        height: 3;
        padding: 0 1;
        layout: horizontal;
    }

    #filters Input {
        width: 1fr;
        margin-right: 1;
    }

    #filters .filter-label {
        width: auto;
        padding: 1 1 0 0;
        color: $text-muted;
    }

    #table-container {
        height: 1fr;
        border-top: solid $primary;
    }

    #details {
        height: 7;
        border-top: solid $primary;
        padding: 1;
    }

    #details-path {
        color: $text-muted;
    }

    #details-info {
        color: $text;
    }

    #playback-status {
        color: $success;
        text-style: bold;
    }

    #status {
        height: 1;
        padding: 0 1;
        background: $surface;
        color: $text-muted;
    }

    ListView {
        height: 1fr;
    }

    ListItem {
        padding: 0 1;
    }

    ListItem.selected {
        background: $accent;
    }

    DataTable {
        height: 1fr;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("space", "toggle_play", "Play/Stop"),
        Binding("s", "stop_play", "Stop", show=False),
        Binding("c", "copy_path", "Copy Path"),
        Binding("o", "open_folder", "Open Folder"),
        Binding("r", "refresh", "Refresh"),
        Binding("/", "focus_search", "Search"),
        Binding("escape", "clear_filters", "Clear"),
        Binding("t", "edit_tags", "Edit Tags"),
        Binding("T", "bulk_edit_tags", "Bulk Tags"),
        Binding("a", "toggle_autoplay", "Autoplay"),
    ]

    def __init__(self, db_path: Path):
        super().__init__()
        self.db_path = db_path
        self.conn = database.load_database(db_path)
        self.selected_tags: set[str] = set()
        self._tag_id_map: dict[str, str] = {}  # widget id -> tag name
        self.current_samples = []
        self.displayed_count = 0
        self.batch_size = 1000
        self.selected_sample = None
        self.player = AudioPlayer()
        self.autoplay = False

    def compose(self) -> ComposeResult:
        yield Header()
        with Container(id="main"):
            with Vertical(id="sidebar"):
                yield Label("Tags", id="sidebar-title")
                yield ListView(id="tag-list")
            with Vertical(id="content"):
                with Horizontal(id="filters"):
                    yield Label("Search:", classes="filter-label")
                    yield Input(placeholder="filename...", id="search-input")
                    yield Label("BPM:", classes="filter-label")
                    yield Input(placeholder="120-130", id="bpm-input")
                    yield Label("Key:", classes="filter-label")
                    yield Input(placeholder="C, Am...", id="key-input")
                with Container(id="table-container"):
                    yield DataTable(id="sample-table")
                with Vertical(id="details"):
                    yield Static("Select a sample", id="details-path")
                    yield Static("", id="details-info")
                    yield Static("", id="playback-status")
                yield Static("", id="status")
        yield Footer()

    def on_mount(self) -> None:
        """Set up the UI on mount."""
        self.populate_tags()
        self.setup_table()
        self.refresh_samples()

    def populate_tags(self) -> None:
        """Populate the tag list from scratch (used on mount/refresh)."""
        items = self._build_tag_items()
        async def _do_populate() -> None:
            tag_list = self.query_one("#tag-list", ListView)
            await tag_list.clear()
            await tag_list.extend(items)
        self.call_later(_do_populate)

    def _build_tag_items(self) -> list[ListItem]:
        """Build tag list items based on current selection (drill-down).

        Returns the list of ListItem widgets (does NOT mount them).
        """
        self._tag_id_map.clear()

        selected = list(self.selected_tags) if self.selected_tags else None
        self._tag_counts = database.get_tags(self.conn, selected=selected)

        total = database.count_samples(self.conn)
        items: list[ListItem] = [ListItem(Label(f"All ({total})"), id="tag-all")]

        for tag_name, count in self._tag_counts.items():
            safe_id = "tag-" + tag_name.replace(" ", "-").replace("(", "").replace(")", "")
            self._tag_id_map[safe_id] = tag_name
            prefix = "\\[x]" if tag_name in self.selected_tags else "\\[ ]"
            items.append(
                ListItem(Label(f"{prefix} {tag_name} ({count})"), id=safe_id)
            )
        return items

    def _refresh_tag_list(self) -> None:
        """Update the tag list after selection changes (drill-down).

        Updates labels in-place where possible to avoid async removal issues.
        Falls back to async rebuild when the tag set composition changes.
        """
        tag_list = self.query_one("#tag-list", ListView)

        selected = list(self.selected_tags) if self.selected_tags else None
        self._tag_counts = database.get_tags(self.conn, selected=selected)
        total = database.count_samples(self.conn)

        # Build the desired state as a list of (id, label_text)
        new_items: list[tuple[str, str]] = [("tag-all", f"All ({total})")]
        self._tag_id_map.clear()
        for tag_name, count in self._tag_counts.items():
            safe_id = "tag-" + tag_name.replace(" ", "-").replace("(", "").replace(")", "")
            self._tag_id_map[safe_id] = tag_name
            prefix = "\\[x]" if tag_name in self.selected_tags else "\\[ ]"
            new_items.append((safe_id, f"{prefix} {tag_name} ({count})"))

        # Check if we can update in-place (same IDs in same order)
        existing_ids = [child.id for child in tag_list.children]
        new_ids = [item_id for item_id, _ in new_items]

        if existing_ids == new_ids:
            # Same tags — just update labels in-place
            for child, (_, label_text) in zip(tag_list.children, new_items):
                label = child.query_one(Label)
                label.update(label_text)
        else:
            # Tag set changed — schedule async rebuild
            self._async_rebuild_tags(new_items)

    def _async_rebuild_tags(self, new_items: list[tuple[str, str]]) -> None:
        """Schedule an async rebuild of the tag list."""
        async def _do_rebuild() -> None:
            tag_list = self.query_one("#tag-list", ListView)
            await tag_list.clear()
            items = [
                ListItem(Label(label_text), id=item_id)
                for item_id, label_text in new_items
            ]
            await tag_list.extend(items)
        self.call_later(_do_rebuild)

    def setup_table(self) -> None:
        """Set up the data table columns."""
        table = self.query_one("#sample-table", DataTable)
        table.cursor_type = "row"
        table.add_columns("Tags", "BPM", "Key", "Dur", "Size", "Filename")

    def refresh_samples(self) -> None:
        """Refresh the sample list based on current filters."""
        search_input = self.query_one("#search-input", Input)
        bpm_input = self.query_one("#bpm-input", Input)
        key_input = self.query_one("#key-input", Input)

        query = search_input.value.strip() or None

        bpm_min = bpm_max = None
        bpm_text = bpm_input.value.strip()
        if bpm_text:
            if "-" in bpm_text:
                parts = bpm_text.split("-")
                try:
                    bpm_min = float(parts[0])
                    bpm_max = float(parts[1])
                except (ValueError, IndexError):
                    pass
            else:
                try:
                    bpm_min = bpm_max = float(bpm_text)
                except ValueError:
                    pass

        key = key_input.value.strip().upper() or None

        self.current_samples = database.search_samples(
            self.conn,
            tags=list(self.selected_tags) if self.selected_tags else None,
            bpm_min=bpm_min,
            bpm_max=bpm_max,
            key=key,
            query=query,
        )

        table = self.query_one("#sample-table", DataTable)
        table.clear()
        self.displayed_count = 0

        # Load initial batch
        self.load_more_samples()

    def load_more_samples(self) -> None:
        """Load next batch of samples into the table."""
        table = self.query_one("#sample-table", DataTable)

        start = self.displayed_count
        end = min(start + self.batch_size, len(self.current_samples))

        if start >= len(self.current_samples):
            return  # Nothing more to load

        for sample in self.current_samples[start:end]:
            tags_str = ", ".join(sample.get("tags", []))
            bpm = f"{sample['bpm']:.0f}" if sample.get("bpm") else "-"
            key_val = sample.get("key") or "-"
            dur = sample.get("duration_sec", 0)
            dur_str = f"{dur:.1f}s" if dur < 60 else f"{dur/60:.1f}m"
            filename = sample.get("filename", "?")

            # Use cached file size from database
            size_bytes = sample.get("file_size")
            if size_bytes:
                if size_bytes < 1024:
                    size_str = f"{size_bytes}B"
                elif size_bytes < 1024 * 1024:
                    size_str = f"{size_bytes / 1024:.0f}K"
                else:
                    size_str = f"{size_bytes / (1024 * 1024):.1f}M"
            else:
                size_str = "-"

            table.add_row(tags_str, bpm, key_val, dur_str, size_str, filename)

        self.displayed_count = end
        self.update_status()

    def update_status(self) -> None:
        """Update the status bar."""
        status = self.query_one("#status", Static)
        total = len(self.current_samples)
        if self.displayed_count < total:
            status.update(f"Showing {self.displayed_count} of {total} samples (scroll for more)")
        else:
            status.update(f"{total} samples")

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        """Handle tag selection - toggle tags in/out of selected set."""
        item_id = event.item.id or ""

        if item_id == "tag-all":
            self.selected_tags.clear()
        elif item_id in self._tag_id_map:
            tag_name = self._tag_id_map[item_id]
            if tag_name in self.selected_tags:
                self.selected_tags.discard(tag_name)
            else:
                self.selected_tags.add(tag_name)

        self._refresh_tag_list()
        self.refresh_samples()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Handle sample selection (Enter key) - auto-play."""
        if event.row_key is not None:
            row_index = event.cursor_row
            if 0 <= row_index < len(self.current_samples):
                self.selected_sample = self.current_samples[row_index]
                self.update_details()
                # Auto-play on Enter
                self.action_toggle_play()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        """Handle sample highlight (cursor move)."""
        if event.row_key is not None:
            row_index = event.cursor_row
            if 0 <= row_index < len(self.current_samples):
                new_sample = self.current_samples[row_index]
                changed = self.selected_sample and new_sample.get("path") != self.selected_sample.get("path")
                if changed:
                    self.player.stop()
                self.selected_sample = new_sample
                self.update_details()
                if self.autoplay and changed:
                    filepath = new_sample.get("path")
                    if filepath and Path(filepath).exists():
                        self.player.play(filepath)
                        self.update_details()

            # Load more samples when near the bottom (within 100 rows)
            if row_index >= self.displayed_count - 100:
                if self.displayed_count < len(self.current_samples):
                    self.load_more_samples()

    def action_toggle_play(self) -> None:
        """Toggle playback, or toggle tag selection if tag list is focused."""
        focused = self.focused
        if isinstance(focused, ListView):
            # Space inside tag list toggles the highlighted tag
            highlighted = focused.highlighted_child
            if highlighted is not None:
                item_id = highlighted.id or ""
                if item_id == "tag-all":
                    self.selected_tags.clear()
                elif item_id in self._tag_id_map:
                    tag_name = self._tag_id_map[item_id]
                    if tag_name in self.selected_tags:
                        self.selected_tags.discard(tag_name)
                    else:
                        self.selected_tags.add(tag_name)
                self._refresh_tag_list()
                self.refresh_samples()
            return
        if self.selected_sample:
            filepath = self.selected_sample.get("path")
            if filepath and Path(filepath).exists():
                playing = self.player.toggle(filepath)
                self.update_details()
                if not playing:
                    self.notify("Stopped")
            else:
                self.notify("File not found", severity="error")

    def action_stop_play(self) -> None:
        """Stop playback."""
        self.player.stop()
        self.update_details()

    def action_toggle_autoplay(self) -> None:
        """Toggle autoplay on cursor move."""
        self.autoplay = not self.autoplay
        state = "ON" if self.autoplay else "OFF"
        self.notify(f"Autoplay {state}")

    def update_details(self) -> None:
        """Update the details panel."""
        if not self.selected_sample:
            return

        s = self.selected_sample
        path_widget = self.query_one("#details-path", Static)
        info_widget = self.query_one("#details-info", Static)
        playback_widget = self.query_one("#playback-status", Static)

        path_widget.update(s.get("path", ""))

        parts = []
        sample_tags = s.get("tags", [])
        if sample_tags:
            parts.append(", ".join(sample_tags))
        if s.get("bpm"):
            parts.append(f"{s['bpm']:.0f} BPM")
        if s.get("key"):
            parts.append(f"Key: {s['key']}")
        if s.get("duration_sec"):
            parts.append(f"{s['duration_sec']:.2f}s")
        if s.get("sample_rate"):
            parts.append(f"{s['sample_rate']}Hz")

        # Use cached file size
        size_bytes = s.get("file_size")
        if size_bytes:
            if size_bytes < 1024:
                parts.append(f"{size_bytes}B")
            elif size_bytes < 1024 * 1024:
                parts.append(f"{size_bytes / 1024:.1f}KB")
            else:
                parts.append(f"{size_bytes / (1024 * 1024):.1f}MB")

        if s.get("is_oneshot"):
            parts.append("One-shot")
        elif s.get("is_loop"):
            parts.append("Loop")

        info_widget.update(" │ ".join(parts))

        # Update playback status
        if self.player.is_playing and self.player.current_file == s.get("path"):
            playback_widget.update("▶ Playing... (Space to stop)")
        else:
            playback_widget.update("Press Space to play")

    def action_edit_tags(self) -> None:
        """Edit tags for the highlighted sample."""
        if not self.selected_sample:
            return
        path = self.selected_sample["path"]
        current = self.selected_sample.get("tags", [])

        def on_result(result: tuple[list[str], list[str]] | None) -> None:
            if result is None:
                return
            add, remove = result
            database.bulk_update_tags(self.conn, [path], add, remove)
            self.selected_sample["tags"] = database.get_sample_tags(self.conn, path)
            self._refresh_tag_list()
            self.refresh_samples()

        self.push_screen(
            TagEditorModal(self.selected_sample["filename"], current),
            on_result,
        )

    def action_bulk_edit_tags(self) -> None:
        """Edit tags for all currently displayed samples."""
        if not self.current_samples:
            return
        count = len(self.current_samples)

        def on_result(result: tuple[list[str], list[str]] | None) -> None:
            if result is None:
                return
            add, remove = result
            paths = [s["path"] for s in self.current_samples]
            database.bulk_update_tags(self.conn, paths, add, remove)
            self._refresh_tag_list()
            self.refresh_samples()
            self.notify(f"Updated {len(paths)} samples")

        self.push_screen(
            TagEditorModal(f"{count} samples"),
            on_result,
        )

    def on_input_changed(self, event: Input.Changed) -> None:
        """Handle filter input changes."""
        self.refresh_samples()

    def action_copy_path(self) -> None:
        """Copy selected sample path to clipboard."""
        if self.selected_sample:
            try:
                import pyperclip
                pyperclip.copy(self.selected_sample.get("path", ""))
                self.notify("Path copied to clipboard")
            except Exception:
                self.notify("Could not copy to clipboard", severity="error")

    def action_open_folder(self) -> None:
        """Open the folder containing the selected sample."""
        if self.selected_sample:
            import subprocess
            import sys

            path = Path(self.selected_sample.get("path", ""))
            folder = path.parent

            if sys.platform == "darwin":
                subprocess.run(["open", str(folder)])
            elif sys.platform == "linux":
                subprocess.run(["xdg-open", str(folder)])
            elif sys.platform == "win32":
                subprocess.run(["explorer", str(folder)])

    def action_focus_search(self) -> None:
        """Focus the search input."""
        self.query_one("#search-input", Input).focus()

    def action_clear_filters(self) -> None:
        """Clear all filters."""
        self.query_one("#search-input", Input).value = ""
        self.query_one("#bpm-input", Input).value = ""
        self.query_one("#key-input", Input).value = ""
        self.selected_tags.clear()
        self._refresh_tag_list()
        self.refresh_samples()

    def action_refresh(self) -> None:
        """Reload the database."""
        self.player.stop()
        database.close(self.conn)
        self.conn = database.load_database(self.db_path)
        self.populate_tags()
        self.refresh_samples()
        self.notify("Database reloaded")


def run_browser(db_path: Path) -> None:
    """Run the sample browser."""
    app = SampleBrowser(db_path)
    try:
        app.run()
    finally:
        # Ensure playback stops when app closes
        app.player.stop()
