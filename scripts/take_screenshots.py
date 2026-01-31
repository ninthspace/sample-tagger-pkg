"""Generate SVG screenshots of the TUI for documentation."""

import asyncio
import tempfile
from pathlib import Path

from sample_tagger import database
from sample_tagger.tui import SampleBrowser, TagEditorModal


SAMPLES = [
    {"path": "/samples/drums/kick_808.wav", "filename": "kick_808.wav", "folder": "drums",
     "duration_sec": 0.25, "sample_rate": 44100, "file_size": 22050,
     "tags": ["drums", "kick"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/drums/kick_hard.wav", "filename": "kick_hard.wav", "folder": "drums",
     "duration_sec": 0.18, "sample_rate": 44100, "file_size": 15876,
     "tags": ["drums", "kick"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/drums/snare_crack.wav", "filename": "snare_crack.wav", "folder": "drums",
     "duration_sec": 0.32, "sample_rate": 44100, "file_size": 28224,
     "tags": ["drums", "snare"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/drums/hat_closed.wav", "filename": "hat_closed.wav", "folder": "drums",
     "duration_sec": 0.08, "sample_rate": 44100, "file_size": 7056,
     "tags": ["drums", "hihat"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/drums/hat_open.wav", "filename": "hat_open.wav", "folder": "drums",
     "duration_sec": 0.45, "sample_rate": 44100, "file_size": 39690,
     "tags": ["drums", "hihat"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/drums/clap_vinyl.wav", "filename": "clap_vinyl.wav", "folder": "drums",
     "duration_sec": 0.28, "sample_rate": 44100, "file_size": 24696,
     "tags": ["drums", "clap"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/bass/sub_C1.wav", "filename": "sub_C1.wav", "folder": "bass",
     "duration_sec": 2.0, "sample_rate": 44100, "file_size": 176400,
     "bpm": 128.0, "key": "C", "tags": ["bass", "sub"], "is_loop": True, "is_oneshot": False},
    {"path": "/samples/bass/reese_Dm.wav", "filename": "reese_Dm.wav", "folder": "bass",
     "duration_sec": 4.0, "sample_rate": 44100, "file_size": 352800,
     "bpm": 140.0, "key": "Dm", "tags": ["bass", "reese"], "is_loop": True, "is_oneshot": False},
    {"path": "/samples/bass/acid_303.wav", "filename": "acid_303.wav", "folder": "bass",
     "duration_sec": 2.5, "sample_rate": 44100, "file_size": 220500,
     "bpm": 135.0, "key": "F", "tags": ["bass", "acid"], "is_loop": True, "is_oneshot": False},
    {"path": "/samples/synth/pad_lush_Am.wav", "filename": "pad_lush_Am.wav", "folder": "synth",
     "duration_sec": 8.0, "sample_rate": 44100, "file_size": 705600,
     "key": "Am", "tags": ["synth", "pad"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/synth/lead_saw_E.wav", "filename": "lead_saw_E.wav", "folder": "synth",
     "duration_sec": 1.5, "sample_rate": 44100, "file_size": 132300,
     "key": "E", "tags": ["synth", "lead"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/synth/stab_minor.wav", "filename": "stab_minor.wav", "folder": "synth",
     "duration_sec": 0.6, "sample_rate": 44100, "file_size": 52920,
     "tags": ["synth", "stab"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/fx/riser_white.wav", "filename": "riser_white.wav", "folder": "fx",
     "duration_sec": 4.0, "sample_rate": 44100, "file_size": 352800,
     "tags": ["fx", "riser"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/fx/impact_reverb.wav", "filename": "impact_reverb.wav", "folder": "fx",
     "duration_sec": 2.5, "sample_rate": 44100, "file_size": 220500,
     "tags": ["fx", "impact"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/fx/sweep_down.wav", "filename": "sweep_down.wav", "folder": "fx",
     "duration_sec": 3.0, "sample_rate": 44100, "file_size": 264600,
     "tags": ["fx", "sweep"], "is_loop": False, "is_oneshot": True},
    {"path": "/samples/loops/break_amen.wav", "filename": "break_amen.wav", "folder": "loops",
     "duration_sec": 6.85, "sample_rate": 44100, "file_size": 604170,
     "bpm": 140.0, "tags": ["drums", "break"], "is_loop": True, "is_oneshot": False},
    {"path": "/samples/loops/toploop_house.wav", "filename": "toploop_house.wav", "folder": "loops",
     "duration_sec": 4.0, "sample_rate": 44100, "file_size": 352800,
     "bpm": 124.0, "tags": ["drums", "toploop"], "is_loop": True, "is_oneshot": False},
]


def create_test_db(path: Path) -> None:
    conn = database.init_db(path)
    database.save_samples(conn, SAMPLES)
    database.close(conn)


async def screenshot_browser(db_path: Path, out_dir: Path) -> None:
    """Take a screenshot of the main browser view."""
    app = SampleBrowser(db_path)

    async with app.run_test(size=(120, 32)) as pilot:
        # Let the app settle
        await pilot.pause()

        # Click on the table area to focus it, then move cursor down a couple
        table = app.query_one("#sample-table")
        table.focus()
        await pilot.pause()
        await pilot.press("down")
        await pilot.press("down")
        await pilot.pause()

        # Take main screenshot
        path = out_dir / "browser.svg"
        app.save_screenshot(str(path))
        print(f"Saved: {path}")


async def screenshot_tag_filter(db_path: Path, out_dir: Path) -> None:
    """Take a screenshot with tag filters active."""
    app = SampleBrowser(db_path)

    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause()

        # Click on drums tag to filter
        tag_list = app.query_one("#tag-list")
        tag_list.focus()
        await pilot.pause()
        # Move down to "drums" (first real tag after "All")
        await pilot.press("down")
        await pilot.press("enter")
        await pilot.pause()

        # Focus back to table
        table = app.query_one("#sample-table")
        table.focus()
        await pilot.press("down")
        await pilot.pause()

        path = out_dir / "browser_filtered.svg"
        app.save_screenshot(str(path))
        print(f"Saved: {path}")


async def screenshot_tag_editor(db_path: Path, out_dir: Path) -> None:
    """Take a screenshot of the tag editor modal."""
    app = SampleBrowser(db_path)

    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause()

        # Focus table and move to a sample
        table = app.query_one("#sample-table")
        table.focus()
        await pilot.press("down")
        await pilot.press("down")
        await pilot.pause()

        # Open tag editor
        await pilot.press("t")
        await pilot.pause()

        # Type something in the add field
        await pilot.press("p", "e", "r", "c", "u", "s", "s", "i", "o", "n")
        await pilot.pause()

        path = out_dir / "tag_editor.svg"
        app.save_screenshot(str(path))
        print(f"Saved: {path}")


async def screenshot_search(db_path: Path, out_dir: Path) -> None:
    """Take a screenshot with a search filter active."""
    app = SampleBrowser(db_path)

    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause()

        # Focus search and type
        search = app.query_one("#search-input")
        search.focus()
        await pilot.pause()
        await pilot.press("b", "a", "s", "s")
        await pilot.pause()

        # Move focus to table
        table = app.query_one("#sample-table")
        table.focus()
        await pilot.press("down")
        await pilot.pause()

        path = out_dir / "search.svg"
        app.save_screenshot(str(path))
        print(f"Saved: {path}")


async def main():
    out_dir = Path(__file__).parent.parent / "docs" / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "samples.db"
        create_test_db(db_path)

        await screenshot_browser(db_path, out_dir)
        await screenshot_tag_filter(db_path, out_dir)
        await screenshot_tag_editor(db_path, out_dir)
        await screenshot_search(db_path, out_dir)

    print(f"\nAll screenshots saved to {out_dir}")


if __name__ == "__main__":
    asyncio.run(main())
