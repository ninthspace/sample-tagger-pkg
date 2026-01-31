"""Shared fixtures for sample-tagger tests."""

import sqlite3
import tempfile
from pathlib import Path

import pytest

from sample_tagger import database


@pytest.fixture
def db_conn(tmp_path):
    """Fresh v2 database connection."""
    db_path = tmp_path / "test.db"
    conn = database.init_db(db_path)
    yield conn
    database.close(conn)


@pytest.fixture
def v1_db_path(tmp_path):
    """Create a v1 (category/subcategory) database file and return its path."""
    db_path = tmp_path / "v1.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript("""
        CREATE TABLE samples (
            path TEXT PRIMARY KEY, filename TEXT NOT NULL, folder TEXT,
            duration_sec REAL, sample_rate INTEGER, file_size INTEGER,
            category TEXT, subcategory TEXT,
            bpm REAL, key TEXT, is_loop INTEGER, is_oneshot INTEGER,
            hash TEXT, audio_hash TEXT, analysed_at TEXT, error TEXT
        );
        CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT);
        INSERT INTO samples VALUES (
            '/test/kick.wav', 'kick.wav', 'test', 0.2, 44100, 1024,
            'drums', 'kick', NULL, NULL, 0, 1, 'h1', 'ah1', '2025-01-01', NULL
        );
        INSERT INTO samples VALUES (
            '/test/pad.wav', 'pad.wav', 'test', 5.0, 44100, 50000,
            'synth', 'pad', NULL, 'C', 0, 0, 'h2', 'ah2', '2025-01-01', NULL
        );
        INSERT INTO samples VALUES (
            '/test/bass.wav', 'bass.wav', 'test', 1.0, 44100, 5000,
            'bass', NULL, 120.0, NULL, 1, 0, 'h3', 'ah3', '2025-01-01', NULL
        );
        INSERT INTO samples VALUES (
            '/test/err.wav', 'err.wav', 'test', NULL, NULL, NULL,
            NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, 'load failed'
        );
    """)
    conn.close()
    return db_path


@pytest.fixture
def populated_conn(db_conn):
    """v2 database pre-populated with a variety of tagged samples."""
    samples = [
        {"path": "/s/kick1.wav", "filename": "kick1.wav", "folder": "s",
         "duration_sec": 0.2, "sample_rate": 44100, "file_size": 1000,
         "tags": ["drums", "kick"], "is_loop": False, "is_oneshot": True},
        {"path": "/s/kick2.wav", "filename": "kick2.wav", "folder": "s",
         "duration_sec": 0.15, "sample_rate": 44100, "file_size": 900,
         "tags": ["drums", "kick"], "is_loop": False, "is_oneshot": True},
        {"path": "/s/snare.wav", "filename": "snare.wav", "folder": "s",
         "duration_sec": 0.3, "sample_rate": 44100, "file_size": 1200,
         "tags": ["drums", "snare"], "is_loop": False, "is_oneshot": True},
        {"path": "/s/hat.wav", "filename": "hat.wav", "folder": "s",
         "duration_sec": 0.1, "sample_rate": 44100, "file_size": 500,
         "tags": ["drums", "hihat"], "is_loop": False, "is_oneshot": True},
        {"path": "/s/bass.wav", "filename": "bass.wav", "folder": "s",
         "duration_sec": 2.0, "sample_rate": 44100, "file_size": 20000,
         "bpm": 128.0, "tags": ["bass", "sub"], "is_loop": True, "is_oneshot": False},
        {"path": "/s/pad.wav", "filename": "pad.wav", "folder": "s",
         "duration_sec": 8.0, "sample_rate": 44100, "file_size": 80000,
         "key": "C", "tags": ["synth", "pad"], "is_loop": False, "is_oneshot": True},
        {"path": "/s/riser.wav", "filename": "riser.wav", "folder": "s",
         "duration_sec": 4.0, "sample_rate": 44100, "file_size": 40000,
         "tags": ["fx", "riser"], "is_loop": False, "is_oneshot": True},
    ]
    database.save_samples(db_conn, samples)
    return db_conn
