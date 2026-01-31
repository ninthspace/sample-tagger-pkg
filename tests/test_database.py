"""Tests for database.py — schema, CRUD, tags, migration, search."""

import sqlite3
from pathlib import Path

import pytest

from sample_tagger import database


# ── Schema & init ────────────────────────────────────────────────────

class TestInitDb:
    def test_creates_tables(self, tmp_path):
        conn = database.init_db(tmp_path / "new.db")
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"samples", "tags", "sample_tags", "metadata"} <= tables
        database.close(conn)

    def test_no_category_columns(self, db_conn):
        cols = [r[1] for r in db_conn.execute("PRAGMA table_info(samples)").fetchall()]
        assert "category" not in cols
        assert "subcategory" not in cols

    def test_foreign_keys_enabled(self, db_conn):
        assert db_conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1

    def test_idempotent(self, tmp_path):
        db_path = tmp_path / "idem.db"
        conn1 = database.init_db(db_path)
        database.close(conn1)
        conn2 = database.init_db(db_path)
        tables = {
            r[0]
            for r in conn2.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "samples" in tables
        database.close(conn2)


# ── Migration v1 → v2 ───────────────────────────────────────────────

class TestMigration:
    def test_removes_category_columns(self, v1_db_path):
        conn = database.load_database(v1_db_path)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(samples)").fetchall()]
        assert "category" not in cols
        assert "subcategory" not in cols
        database.close(conn)

    def test_creates_tag_tables(self, v1_db_path):
        conn = database.load_database(v1_db_path)
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "tags" in tables
        assert "sample_tags" in tables
        database.close(conn)

    def test_migrates_category_to_tag(self, v1_db_path):
        conn = database.load_database(v1_db_path)
        tags = database.get_sample_tags(conn, "/test/kick.wav")
        assert set(tags) == {"drums", "kick"}
        database.close(conn)

    def test_migrates_null_subcategory(self, v1_db_path):
        conn = database.load_database(v1_db_path)
        tags = database.get_sample_tags(conn, "/test/bass.wav")
        assert set(tags) == {"bass"}
        database.close(conn)

    def test_errored_samples_get_no_tags(self, v1_db_path):
        conn = database.load_database(v1_db_path)
        tags = database.get_sample_tags(conn, "/test/err.wav")
        assert tags == []
        database.close(conn)

    def test_sets_schema_version(self, v1_db_path):
        conn = database.load_database(v1_db_path)
        assert database.get_metadata(conn, "schema_version") == "2"
        database.close(conn)

    def test_preserves_sample_data(self, v1_db_path):
        conn = database.load_database(v1_db_path)
        sample = database.get_sample(conn, "/test/kick.wav")
        assert sample["filename"] == "kick.wav"
        assert sample["duration_sec"] == 0.2
        assert sample["is_oneshot"] is True  # stored as 1 in v1 fixture
        database.close(conn)

    def test_no_double_migration(self, v1_db_path):
        conn = database.load_database(v1_db_path)
        tags_first = database.get_tags(conn)
        database.close(conn)
        # Reopen
        conn = database.load_database(v1_db_path)
        tags_second = database.get_tags(conn)
        assert tags_first == tags_second
        database.close(conn)

    def test_fk_re_enabled_after_migration(self, v1_db_path):
        conn = database.load_database(v1_db_path)
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        database.close(conn)

    def test_all_samples_survive_migration(self, v1_db_path):
        conn = database.load_database(v1_db_path)
        assert database.count_samples(conn) == 4  # 3 ok + 1 error
        database.close(conn)


# ── Tag CRUD ─────────────────────────────────────────────────────────

class TestTagCRUD:
    def test_save_and_get_tags(self, db_conn):
        database.save_sample(db_conn, {
            "path": "/x.wav", "filename": "x.wav",
            "tags": ["drums", "kick"],
        })
        assert set(database.get_sample_tags(db_conn, "/x.wav")) == {"drums", "kick"}

    def test_save_tags_replaces(self, db_conn):
        database.save_sample(db_conn, {
            "path": "/x.wav", "filename": "x.wav",
            "tags": ["drums", "kick"],
        })
        database.save_sample(db_conn, {
            "path": "/x.wav", "filename": "x.wav",
            "tags": ["fx", "impact"],
        })
        assert set(database.get_sample_tags(db_conn, "/x.wav")) == {"fx", "impact"}

    def test_empty_tags_clears(self, db_conn):
        database.save_sample(db_conn, {
            "path": "/x.wav", "filename": "x.wav",
            "tags": ["drums"],
        })
        database.save_sample(db_conn, {
            "path": "/x.wav", "filename": "x.wav",
            "tags": [],
        })
        assert database.get_sample_tags(db_conn, "/x.wav") == []

    def test_save_without_tags_key_preserves(self, db_conn):
        database.save_sample(db_conn, {
            "path": "/x.wav", "filename": "x.wav",
            "tags": ["drums", "kick"],
        })
        # Update without tags key — should not touch existing tags
        database.save_sample(db_conn, {
            "path": "/x.wav", "filename": "x.wav",
            "duration_sec": 1.0,
        })
        assert set(database.get_sample_tags(db_conn, "/x.wav")) == {"drums", "kick"}

    def test_null_tags_skipped(self, db_conn):
        # Create sample first so FK is satisfied
        database.save_sample(db_conn, {
            "path": "/x.wav", "filename": "x.wav",
            "tags": ["placeholder"],
        })
        # Now call save_tags directly with None and empty values
        database.save_tags(db_conn, "/x.wav", ["drums", None, "", "kick"])
        tags = database.get_sample_tags(db_conn, "/x.wav")
        assert "" not in tags
        assert None not in tags
        assert set(tags) == {"drums", "kick"}

    def test_tags_case_insensitive_storage(self, db_conn):
        database.save_sample(db_conn, {
            "path": "/a.wav", "filename": "a.wav",
            "tags": ["Drums"],
        })
        database.save_sample(db_conn, {
            "path": "/b.wav", "filename": "b.wav",
            "tags": ["drums"],
        })
        # Both should map to the same tag due to COLLATE NOCASE
        all_tags = database.get_tags(db_conn)
        # Should appear once (whichever case was inserted first)
        drum_keys = [k for k in all_tags if k.lower() == "drums"]
        assert len(drum_keys) == 1
        assert all_tags[drum_keys[0]] == 2


# ── get_tags (drill-down) ───────────────────────────────────────────

class TestGetTags:
    def test_unscoped_returns_all(self, populated_conn):
        tags = database.get_tags(populated_conn)
        assert "drums" in tags
        assert "bass" in tags
        assert "synth" in tags
        assert "fx" in tags

    def test_unscoped_counts(self, populated_conn):
        tags = database.get_tags(populated_conn)
        assert tags["drums"] == 4  # kick1, kick2, snare, hat
        assert tags["kick"] == 2

    def test_scoped_filters_unrelated(self, populated_conn):
        tags = database.get_tags(populated_conn, selected=["drums"])
        assert "drums" in tags
        assert "kick" in tags
        assert "snare" in tags
        assert "hihat" in tags
        # Tags that don't co-occur with drums should be absent
        assert "bass" not in tags
        assert "synth" not in tags
        assert "fx" not in tags

    def test_scoped_counts_correct(self, populated_conn):
        tags = database.get_tags(populated_conn, selected=["drums"])
        assert tags["drums"] == 4
        assert tags["kick"] == 2
        assert tags["snare"] == 1

    def test_scoped_two_tags(self, populated_conn):
        tags = database.get_tags(populated_conn, selected=["drums", "kick"])
        assert set(tags.keys()) == {"drums", "kick"}
        assert tags["drums"] == 2
        assert tags["kick"] == 2

    def test_scoped_no_match(self, populated_conn):
        tags = database.get_tags(populated_conn, selected=["drums", "pad"])
        assert tags == {}

    def test_scoped_single_specific(self, populated_conn):
        tags = database.get_tags(populated_conn, selected=["bass"])
        assert "bass" in tags
        assert "sub" in tags
        assert "drums" not in tags


# ── search_samples ───────────────────────────────────────────────────

class TestSearchSamples:
    def test_no_filters(self, populated_conn):
        results = database.search_samples(populated_conn)
        assert len(results) == 7

    def test_single_tag(self, populated_conn):
        results = database.search_samples(populated_conn, tags=["drums"])
        assert len(results) == 4
        for r in results:
            assert "drums" in r["tags"]

    def test_and_logic(self, populated_conn):
        results = database.search_samples(populated_conn, tags=["drums", "kick"])
        assert len(results) == 2
        for r in results:
            assert "drums" in r["tags"]
            assert "kick" in r["tags"]

    def test_no_match(self, populated_conn):
        results = database.search_samples(populated_conn, tags=["drums", "pad"])
        assert len(results) == 0

    def test_bpm_filter(self, populated_conn):
        results = database.search_samples(populated_conn, bpm_min=120, bpm_max=130)
        assert len(results) == 1
        assert results[0]["path"] == "/s/bass.wav"

    def test_key_filter(self, populated_conn):
        results = database.search_samples(populated_conn, key="C")
        assert len(results) == 1
        assert results[0]["path"] == "/s/pad.wav"

    def test_oneshot_filter(self, populated_conn):
        results = database.search_samples(populated_conn, oneshot_only=True)
        assert all(r["is_oneshot"] for r in results)

    def test_loop_filter(self, populated_conn):
        results = database.search_samples(populated_conn, loop_only=True)
        assert all(r["is_loop"] for r in results)

    def test_query_filter(self, populated_conn):
        results = database.search_samples(populated_conn, query="kick")
        assert len(results) == 2

    def test_limit(self, populated_conn):
        results = database.search_samples(populated_conn, limit=3)
        assert len(results) == 3

    def test_results_include_tags(self, populated_conn):
        results = database.search_samples(populated_conn)
        for r in results:
            assert "tags" in r
            assert isinstance(r["tags"], list)

    def test_combined_filters(self, populated_conn):
        results = database.search_samples(
            populated_conn, tags=["drums"], oneshot_only=True, query="kick"
        )
        assert len(results) == 2
        for r in results:
            assert "kick" in r["filename"]
            assert r["is_oneshot"]


# ── Bulk operations ──────────────────────────────────────────────────

class TestBulkOps:
    def test_save_samples_batch(self, db_conn):
        samples = [
            {"path": f"/b/{i}.wav", "filename": f"{i}.wav", "tags": ["drums"]}
            for i in range(50)
        ]
        database.save_samples(db_conn, samples)
        assert database.count_samples(db_conn) == 50
        tags = database.get_tags(db_conn)
        assert tags["drums"] == 50

    def test_attach_tags_bulk(self, populated_conn):
        # get_all_samples uses _attach_tags_bulk internally
        samples = database.get_all_samples(populated_conn)
        for s in samples:
            assert "tags" in s
            assert len(s["tags"]) > 0

    def test_get_sample_includes_tags(self, populated_conn):
        sample = database.get_sample(populated_conn, "/s/kick1.wav")
        assert sample is not None
        assert set(sample["tags"]) == {"drums", "kick"}

    def test_get_all_samples_excludes_errors(self, db_conn):
        database.save_sample(db_conn, {
            "path": "/ok.wav", "filename": "ok.wav", "tags": ["drums"],
        })
        database.save_sample(db_conn, {
            "path": "/err.wav", "filename": "err.wav", "error": "broken",
        })
        results = database.get_all_samples(db_conn)
        assert len(results) == 1

    def test_get_all_samples_including_errors(self, db_conn):
        database.save_sample(db_conn, {
            "path": "/ok.wav", "filename": "ok.wav", "tags": ["drums"],
        })
        database.save_sample(db_conn, {
            "path": "/err.wav", "filename": "err.wav", "error": "broken",
        })
        results = database.get_all_samples_including_errors(db_conn)
        assert len(results) == 2


# ── Metadata ─────────────────────────────────────────────────────────

class TestMetadata:
    def test_set_and_get(self, db_conn):
        database.set_metadata(db_conn, "foo", "bar")
        assert database.get_metadata(db_conn, "foo") == "bar"

    def test_upsert(self, db_conn):
        database.set_metadata(db_conn, "foo", "bar")
        database.set_metadata(db_conn, "foo", "baz")
        assert database.get_metadata(db_conn, "foo") == "baz"

    def test_missing_returns_none(self, db_conn):
        assert database.get_metadata(db_conn, "nonexistent") is None


# ── Utility functions ────────────────────────────────────────────────

class TestUtils:
    def test_get_keys(self, populated_conn):
        keys = database.get_keys(populated_conn)
        assert "C" in keys

    def test_get_bpm_range(self, populated_conn):
        mn, mx = database.get_bpm_range(populated_conn)
        assert mn == 128.0
        assert mx == 128.0

    def test_get_bpm_range_empty(self, db_conn):
        mn, mx = database.get_bpm_range(db_conn)
        assert mn == 0.0
        assert mx == 0.0

    def test_find_by_audio_hash(self, populated_conn):
        sample = database.get_sample(populated_conn, "/s/kick1.wav")
        if sample and sample.get("audio_hash"):
            found = database.find_by_audio_hash(populated_conn, sample["audio_hash"])
            assert found is not None

    def test_find_by_audio_hash_not_found(self, db_conn):
        assert database.find_by_audio_hash(db_conn, "nonexistent") is None

    def test_count_samples(self, populated_conn):
        assert database.count_samples(populated_conn) == 7


# ── bulk_update_tags ─────────────────────────────────────────────────

class TestBulkUpdateTags:
    def test_bulk_add_tags(self, populated_conn):
        paths = ["/s/kick1.wav", "/s/kick2.wav"]
        database.bulk_update_tags(populated_conn, paths, add=["808"], remove=[])
        for p in paths:
            assert "808" in database.get_sample_tags(populated_conn, p)

    def test_bulk_remove_tags(self, populated_conn):
        paths = ["/s/kick1.wav", "/s/kick2.wav"]
        database.bulk_update_tags(populated_conn, paths, add=[], remove=["kick"])
        for p in paths:
            tags = database.get_sample_tags(populated_conn, p)
            assert "kick" not in tags
            assert "drums" in tags  # other tags preserved

    def test_bulk_add_and_remove(self, populated_conn):
        paths = ["/s/kick1.wav", "/s/snare.wav"]
        database.bulk_update_tags(populated_conn, paths, add=["percussion"], remove=["drums"])
        for p in paths:
            tags = database.get_sample_tags(populated_conn, p)
            assert "percussion" in tags
            assert "drums" not in tags

    def test_bulk_remove_nonexistent_tag(self, populated_conn):
        paths = ["/s/kick1.wav"]
        # Should not raise
        database.bulk_update_tags(populated_conn, paths, add=[], remove=["nonexistent"])
        tags = database.get_sample_tags(populated_conn, "/s/kick1.wav")
        assert set(tags) == {"drums", "kick"}

    def test_bulk_case_insensitive(self, populated_conn):
        paths = ["/s/kick1.wav"]
        database.bulk_update_tags(populated_conn, paths, add=[], remove=["KICK"])
        tags = database.get_sample_tags(populated_conn, "/s/kick1.wav")
        assert "kick" not in [t.lower() for t in tags]
        assert "drums" in tags
