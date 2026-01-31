"""SQLite database module for sample metadata storage."""

import sqlite3
from pathlib import Path
from typing import Optional


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS samples (
    path TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    folder TEXT,
    duration_sec REAL,
    sample_rate INTEGER,
    file_size INTEGER,
    bpm REAL,
    key TEXT,
    is_loop INTEGER,
    is_oneshot INTEGER,
    hash TEXT,
    audio_hash TEXT,
    analysed_at TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE IF NOT EXISTS sample_tags (
    sample_path TEXT NOT NULL REFERENCES samples(path) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (sample_path, tag_id)
);

CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE INDEX IF NOT EXISTS idx_bpm ON samples(bpm);
CREATE INDEX IF NOT EXISTS idx_key ON samples(key);
CREATE INDEX IF NOT EXISTS idx_is_loop ON samples(is_loop);
CREATE INDEX IF NOT EXISTS idx_is_oneshot ON samples(is_oneshot);
CREATE INDEX IF NOT EXISTS idx_audio_hash ON samples(audio_hash);
CREATE INDEX IF NOT EXISTS idx_sample_tags_tag ON sample_tags(tag_id);
"""

SAMPLE_COLUMNS = [
    "path", "filename", "folder", "duration_sec", "sample_rate", "file_size",
    "bpm", "key", "is_loop", "is_oneshot",
    "hash", "audio_hash", "analysed_at", "error",
]


def _row_to_dict(row: sqlite3.Row) -> dict:
    """Convert a sqlite3.Row to a plain dict with booleans restored."""
    d = dict(row)
    # Convert integer booleans back to Python bools
    if d.get("is_loop") is not None:
        d["is_loop"] = bool(d["is_loop"])
    if d.get("is_oneshot") is not None:
        d["is_oneshot"] = bool(d["is_oneshot"])
    return d


def _sample_to_row(sample: dict) -> dict:
    """Normalise a sample dict for insertion (bools -> ints)."""
    row = {}
    for col in SAMPLE_COLUMNS:
        val = sample.get(col)
        if col in ("is_loop", "is_oneshot") and val is not None:
            val = int(bool(val))
        row[col] = val
    return row


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    """Check if a table has a specific column."""
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r[1] == column for r in rows)


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    """Check if a table exists."""
    row = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row[0] > 0


def migrate_if_needed(conn: sqlite3.Connection) -> None:
    """Auto-migrate v1 (category/subcategory) schema to v2 (tags)."""
    if not _table_exists(conn, "samples"):
        return
    if not _has_column(conn, "samples", "category"):
        return  # Already v2

    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("BEGIN")
    try:
        # Collect tag data from old schema before rebuilding
        rows = conn.execute(
            "SELECT path, category, subcategory FROM samples WHERE error IS NULL"
        ).fetchall()
        tag_data: list[tuple[str, str]] = []  # (path, tag_name)
        for row in rows:
            path, cat, subcat = row[0], row[1], row[2]
            if cat is not None:
                tag_data.append((path, cat))
            if subcat is not None:
                tag_data.append((path, subcat))

        # Rebuild samples table without category/subcategory
        conn.execute("ALTER TABLE samples RENAME TO _samples_old")
        conn.execute(
            "CREATE TABLE samples ("
            "path TEXT PRIMARY KEY, filename TEXT NOT NULL, folder TEXT, "
            "duration_sec REAL, sample_rate INTEGER, file_size INTEGER, "
            "bpm REAL, key TEXT, is_loop INTEGER, is_oneshot INTEGER, "
            "hash TEXT, audio_hash TEXT, analysed_at TEXT, error TEXT)"
        )
        conn.execute(
            "INSERT INTO samples (path, filename, folder, duration_sec, sample_rate, "
            "file_size, bpm, key, is_loop, is_oneshot, hash, audio_hash, analysed_at, error) "
            "SELECT path, filename, folder, duration_sec, sample_rate, "
            "file_size, bpm, key, is_loop, is_oneshot, hash, audio_hash, analysed_at, error "
            "FROM _samples_old"
        )
        conn.execute("DROP TABLE _samples_old")

        # Create tags tables (after samples rebuild so FKs reference new table)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS tags ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "name TEXT NOT NULL UNIQUE COLLATE NOCASE)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS sample_tags ("
            "sample_path TEXT NOT NULL REFERENCES samples(path) ON DELETE CASCADE, "
            "tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE, "
            "PRIMARY KEY (sample_path, tag_id))"
        )

        # Populate tags from collected data
        for path, tag_name in tag_data:
            conn.execute(
                "INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag_name,)
            )
            tag_id = conn.execute(
                "SELECT id FROM tags WHERE name = ?", (tag_name,)
            ).fetchone()[0]
            conn.execute(
                "INSERT OR IGNORE INTO sample_tags (sample_path, tag_id) VALUES (?, ?)",
                (path, tag_id),
            )

        # Recreate indexes
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bpm ON samples(bpm)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_key ON samples(key)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_is_loop ON samples(is_loop)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_is_oneshot ON samples(is_oneshot)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audio_hash ON samples(audio_hash)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sample_tags_tag ON sample_tags(tag_id)")

        # Mark schema version
        conn.execute(
            "INSERT INTO metadata (key, value) VALUES ('schema_version', '2') "
            "ON CONFLICT(key) DO UPDATE SET value='2'"
        )

        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def init_db(db_path: Path) -> sqlite3.Connection:
    """Create tables/indexes if needed and return a connection."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA_SQL)
    conn.commit()
    migrate_if_needed(conn)
    return conn


def load_database(db_path: Path) -> sqlite3.Connection:
    """Open an existing database and return a connection."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate_if_needed(conn)
    return conn


def save_tags(conn: sqlite3.Connection, path: str, tags: list[str]) -> None:
    """Set the tags for a sample (replaces existing)."""
    conn.execute("DELETE FROM sample_tags WHERE sample_path = ?", (path,))
    for tag_name in tags:
        if not tag_name:
            continue
        conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag_name,))
        tag_id = conn.execute(
            "SELECT id FROM tags WHERE name = ?", (tag_name,)
        ).fetchone()[0]
        conn.execute(
            "INSERT OR IGNORE INTO sample_tags (sample_path, tag_id) VALUES (?, ?)",
            (path, tag_id),
        )


def get_sample_tags(conn: sqlite3.Connection, path: str) -> list[str]:
    """Get tags for a single sample."""
    rows = conn.execute(
        "SELECT t.name FROM tags t "
        "JOIN sample_tags st ON t.id = st.tag_id "
        "WHERE st.sample_path = ? ORDER BY t.name",
        (path,),
    ).fetchall()
    return [r[0] for r in rows]


def get_tags(
    conn: sqlite3.Connection,
    selected: list[str] | None = None,
) -> dict[str, int]:
    """Get tags with sample counts, optionally scoped to a tag selection.

    When *selected* is provided, only counts samples that have ALL the
    selected tags, giving a drill-down effect.  Selected tags themselves
    are included in the result (so the user can deselect them).
    """
    if not selected:
        rows = conn.execute(
            "SELECT t.name, COUNT(st.sample_path) as cnt "
            "FROM tags t JOIN sample_tags st ON t.id = st.tag_id "
            "JOIN samples s ON st.sample_path = s.path "
            "WHERE s.error IS NULL "
            "GROUP BY t.name ORDER BY cnt DESC"
        ).fetchall()
        return {row[0]: row[1] for row in rows}

    tag_ph = ",".join("?" * len(selected))
    lowered = [t.lower() for t in selected]
    # params: lowered tags + count for the subquery
    params: list = lowered + [len(selected)]
    rows = conn.execute(
        "SELECT t2.name, COUNT(DISTINCT st2.sample_path) as cnt "
        "FROM sample_tags st2 "
        "JOIN tags t2 ON st2.tag_id = t2.id "
        "JOIN samples s ON st2.sample_path = s.path "
        f"WHERE s.error IS NULL AND st2.sample_path IN ("
        f"  SELECT st.sample_path FROM sample_tags st "
        f"  JOIN tags t ON st.tag_id = t.id "
        f"  WHERE LOWER(t.name) IN ({tag_ph}) "
        f"  GROUP BY st.sample_path "
        f"  HAVING COUNT(DISTINCT t.id) = ?"
        f") "
        "GROUP BY t2.name ORDER BY cnt DESC",
        params,
    ).fetchall()
    return {row[0]: row[1] for row in rows}


def _attach_tags_bulk(conn: sqlite3.Connection, samples: list[dict]) -> list[dict]:
    """Attach tags to a list of sample dicts in bulk (avoids N+1)."""
    if not samples:
        return samples
    paths = [s["path"] for s in samples]
    placeholders = ",".join("?" * len(paths))
    rows = conn.execute(
        f"SELECT st.sample_path, t.name FROM sample_tags st "
        f"JOIN tags t ON st.tag_id = t.id "
        f"WHERE st.sample_path IN ({placeholders})",
        paths,
    ).fetchall()
    tag_map: dict[str, list[str]] = {}
    for row in rows:
        tag_map.setdefault(row[0], []).append(row[1])
    for s in samples:
        s["tags"] = sorted(tag_map.get(s["path"], []))
    return samples


def bulk_update_tags(conn: sqlite3.Connection, paths: list[str], add: list[str], remove: list[str]) -> None:
    """Add and/or remove tags for multiple samples."""
    remove_lower = {r.lower() for r in remove}
    for path in paths:
        current = get_sample_tags(conn, path)
        updated = [t for t in current if t.lower() not in remove_lower]
        for tag in add:
            if tag.lower() not in {t.lower() for t in updated}:
                updated.append(tag)
        save_tags(conn, path, updated)
    conn.commit()


def save_sample(conn: sqlite3.Connection, sample: dict) -> None:
    """Upsert a single sample row."""
    row = _sample_to_row(sample)
    cols = list(row.keys())
    placeholders = ", ".join(["?"] * len(cols))
    col_names = ", ".join(cols)
    updates = ", ".join(f"{c}=excluded.{c}" for c in cols if c != "path")
    sql = (
        f"INSERT INTO samples ({col_names}) VALUES ({placeholders}) "
        f"ON CONFLICT(path) DO UPDATE SET {updates}"
    )
    conn.execute(sql, [row[c] for c in cols])
    if "tags" in sample:
        save_tags(conn, sample["path"], sample["tags"])
    conn.commit()


def save_samples(conn: sqlite3.Connection, samples: list[dict]) -> None:
    """Batch upsert multiple sample rows."""
    if not samples:
        return
    row0 = _sample_to_row(samples[0])
    cols = list(row0.keys())
    placeholders = ", ".join(["?"] * len(cols))
    col_names = ", ".join(cols)
    updates = ", ".join(f"{c}=excluded.{c}" for c in cols if c != "path")
    sql = (
        f"INSERT INTO samples ({col_names}) VALUES ({placeholders}) "
        f"ON CONFLICT(path) DO UPDATE SET {updates}"
    )
    rows = [_sample_to_row(s) for s in samples]
    conn.executemany(sql, [[r[c] for c in cols] for r in rows])
    for s in samples:
        if "tags" in s:
            save_tags(conn, s["path"], s["tags"])
    conn.commit()


def get_sample(conn: sqlite3.Connection, path: str) -> Optional[dict]:
    """Get one sample by path."""
    row = conn.execute("SELECT * FROM samples WHERE path = ?", (path,)).fetchone()
    if row:
        d = _row_to_dict(row)
        d["tags"] = get_sample_tags(conn, path)
        return d
    return None


def get_all_samples(conn: sqlite3.Connection) -> list[dict]:
    """Get all samples as list of dicts (excluding errors)."""
    rows = conn.execute("SELECT * FROM samples WHERE error IS NULL").fetchall()
    samples = [_row_to_dict(r) for r in rows]
    return _attach_tags_bulk(conn, samples)


def get_all_samples_including_errors(conn: sqlite3.Connection) -> list[dict]:
    """Get all samples including errored ones."""
    rows = conn.execute("SELECT * FROM samples").fetchall()
    samples = [_row_to_dict(r) for r in rows]
    return _attach_tags_bulk(conn, samples)


def count_samples(conn: sqlite3.Connection) -> int:
    """Count total samples."""
    return conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]


def get_metadata(conn: sqlite3.Connection, key: str) -> Optional[str]:
    """Get a metadata value."""
    row = conn.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
    if row:
        return row[0]
    return None


def set_metadata(conn: sqlite3.Connection, key: str, value: str) -> None:
    """Set a metadata value."""
    conn.execute(
        "INSERT INTO metadata (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    conn.commit()


def search_samples(
    conn: sqlite3.Connection,
    tags: Optional[list[str]] = None,
    bpm_min: Optional[float] = None,
    bpm_max: Optional[float] = None,
    key: Optional[str] = None,
    duration_min: Optional[float] = None,
    duration_max: Optional[float] = None,
    query: Optional[str] = None,
    oneshot_only: bool = False,
    loop_only: bool = False,
    limit: Optional[int] = None,
) -> list[dict]:
    """SQL-based filtering of samples with AND-logic tag filtering."""
    clauses = ["s.error IS NULL"]
    params: list = []

    if tags:
        # AND filtering: sample must have ALL specified tags
        tag_placeholders = ",".join("?" * len(tags))
        clauses.append(
            f"s.path IN ("
            f"SELECT st.sample_path FROM sample_tags st "
            f"JOIN tags t ON st.tag_id = t.id "
            f"WHERE LOWER(t.name) IN ({tag_placeholders}) "
            f"GROUP BY st.sample_path "
            f"HAVING COUNT(DISTINCT t.id) = ?)"
        )
        params.extend(t.lower() for t in tags)
        params.append(len(tags))

    if bpm_min is not None:
        clauses.append("s.bpm >= ?")
        params.append(bpm_min)
    if bpm_max is not None:
        clauses.append("s.bpm <= ?")
        params.append(bpm_max)
    if key:
        clauses.append("UPPER(s.key) = UPPER(?)")
        params.append(key)
    if duration_min is not None:
        clauses.append("s.duration_sec >= ?")
        params.append(duration_min)
    if duration_max is not None:
        clauses.append("s.duration_sec <= ?")
        params.append(duration_max)
    if oneshot_only:
        clauses.append("s.is_oneshot = 1")
    if loop_only:
        clauses.append("s.is_loop = 1")
    if query:
        clauses.append("(s.filename LIKE ? OR s.folder LIKE ? OR s.path LIKE ?)")
        q = f"%{query}%"
        params.extend([q, q, q])

    where = " AND ".join(clauses)
    sql = f"SELECT * FROM samples s WHERE {where} ORDER BY s.filename"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)

    rows = conn.execute(sql, params).fetchall()
    samples = [_row_to_dict(r) for r in rows]
    return _attach_tags_bulk(conn, samples)


def get_keys(conn: sqlite3.Connection) -> dict[str, int]:
    """Get key distribution."""
    rows = conn.execute(
        "SELECT key, COUNT(*) as cnt FROM samples "
        "WHERE error IS NULL AND key IS NOT NULL "
        "GROUP BY key ORDER BY cnt DESC"
    ).fetchall()
    return {row["key"]: row["cnt"] for row in rows}


def get_bpm_range(conn: sqlite3.Connection) -> tuple[float, float]:
    """Get BPM range."""
    row = conn.execute(
        "SELECT MIN(bpm) as mn, MAX(bpm) as mx FROM samples "
        "WHERE error IS NULL AND bpm IS NOT NULL"
    ).fetchone()
    if row and row["mn"] is not None:
        return row["mn"], row["mx"]
    return 0.0, 0.0


def find_by_audio_hash(conn: sqlite3.Connection, audio_hash: str) -> Optional[dict]:
    """Find first existing sample with matching audio_hash."""
    row = conn.execute(
        "SELECT * FROM samples WHERE audio_hash = ? LIMIT 1", (audio_hash,)
    ).fetchone()
    if row:
        return _row_to_dict(row)
    return None


def close(conn: sqlite3.Connection) -> None:
    """Close connection."""
    conn.close()
