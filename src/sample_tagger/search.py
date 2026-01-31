"""Sample database search functionality.

Thin wrapper around database.py for backwards compatibility.
"""

from pathlib import Path
from typing import Optional

from . import database


def load_database(db_path: Path):
    """Load the sample database. Returns a SQLite connection."""
    return database.load_database(db_path)


def search_samples(
    conn,
    tags: Optional[list[str]] = None,
    bpm_min: Optional[float] = None,
    bpm_max: Optional[float] = None,
    key: Optional[str] = None,
    duration_min: Optional[float] = None,
    duration_max: Optional[float] = None,
    query: Optional[str] = None,
    oneshot_only: bool = False,
    loop_only: bool = False,
) -> list[dict]:
    """Filter samples by criteria."""
    return database.search_samples(
        conn,
        tags=tags,
        bpm_min=bpm_min,
        bpm_max=bpm_max,
        key=key,
        duration_min=duration_min,
        duration_max=duration_max,
        query=query,
        oneshot_only=oneshot_only,
        loop_only=loop_only,
    )


def get_tags(conn) -> dict[str, int]:
    """Get all tags with sample counts."""
    return database.get_tags(conn)


def get_keys(conn) -> dict[str, int]:
    """Get key distribution."""
    return database.get_keys(conn)


def get_bpm_range(conn) -> tuple[float, float]:
    """Get BPM range."""
    return database.get_bpm_range(conn)
