"""Tests for analyse.py — classification output format and BPM logic."""

from pathlib import Path
from unittest.mock import patch

import pytest

from sample_tagger.analyse import (
    classify_sample,
    extract_bpm_from_filename,
    get_file_hash,
)


# ── extract_bpm_from_filename ────────────────────────────────────────

class TestExtractBpmFromFilename:
    def test_bpm_suffix(self, tmp_path):
        f = tmp_path / "loop_125bpm.wav"
        f.touch()
        assert extract_bpm_from_filename(f) == 125.0

    def test_bpm_with_space(self, tmp_path):
        f = tmp_path / "loop 130 bpm.wav"
        f.touch()
        assert extract_bpm_from_filename(f) == 130.0

    def test_bpm_in_underscores(self, tmp_path):
        f = tmp_path / "loop_120_bass.wav"
        f.touch()
        assert extract_bpm_from_filename(f) == 120.0

    def test_bpm_prefix(self, tmp_path):
        f = tmp_path / "140_kick_loop.wav"
        f.touch()
        assert extract_bpm_from_filename(f) == 140.0

    def test_bpm_out_of_range_low(self, tmp_path):
        f = tmp_path / "loop_30bpm.wav"
        f.touch()
        assert extract_bpm_from_filename(f) is None

    def test_bpm_out_of_range_high(self, tmp_path):
        f = tmp_path / "loop_250bpm.wav"
        f.touch()
        assert extract_bpm_from_filename(f) is None

    def test_no_bpm(self, tmp_path):
        f = tmp_path / "kick_hard.wav"
        f.touch()
        assert extract_bpm_from_filename(f) is None

    def test_bpm_from_parent_dir(self, tmp_path):
        d = tmp_path / "128bpm_loops"
        d.mkdir()
        f = d / "bass.wav"
        f.touch()
        assert extract_bpm_from_filename(f) == 128.0


# ── classify_sample — output format ─────────────────────────────────

class TestClassifySampleFormat:
    """Verify classify_sample returns tags list, not category/subcategory."""

    @pytest.fixture
    def dummy_audio(self):
        """Minimal audio-like arrays for classify_sample (0.5s one-shot)."""
        import numpy as np
        y = np.random.randn(22050).astype(np.float32)  # 0.5s at 44100
        sr = 44100
        return y, sr

    @pytest.fixture
    def loop_audio(self):
        """Longer audio with repeated transients to simulate a loop (~4s)."""
        import numpy as np
        sr = 44100
        duration = 4.0
        n_samples = int(sr * duration)
        # Create repeating impulses (simulates drum hits every 0.25s = 16 hits)
        y = np.zeros(n_samples, dtype=np.float32)
        interval = int(sr * 0.25)
        for i in range(0, n_samples, interval):
            burst_len = min(1000, n_samples - i)
            y[i:i + burst_len] = np.random.randn(burst_len).astype(np.float32)
        return y, sr

    def test_returns_tags_key(self, dummy_audio, tmp_path):
        y, sr = dummy_audio
        f = tmp_path / "kick_sample.wav"
        f.touch()
        result = classify_sample(y, sr, 0.2, f)
        assert "tags" in result
        assert isinstance(result["tags"], list)

    def test_no_category_key(self, dummy_audio, tmp_path):
        y, sr = dummy_audio
        f = tmp_path / "kick_sample.wav"
        f.touch()
        result = classify_sample(y, sr, 0.2, f)
        assert "category" not in result
        assert "subcategory" not in result

    def test_has_loop_oneshot_flags(self, dummy_audio, tmp_path):
        y, sr = dummy_audio
        f = tmp_path / "kick_sample.wav"
        f.touch()
        result = classify_sample(y, sr, 0.2, f)
        assert "is_loop" in result
        assert "is_oneshot" in result

    def test_kick_filename_tags(self, dummy_audio, tmp_path):
        y, sr = dummy_audio
        f = tmp_path / "kick_hard.wav"
        f.touch()
        result = classify_sample(y, sr, 0.2, f)
        assert result["tags"] == ["drums", "kick"]

    def test_snare_filename_tags(self, dummy_audio, tmp_path):
        y, sr = dummy_audio
        f = tmp_path / "snare_tight.wav"
        f.touch()
        result = classify_sample(y, sr, 0.2, f)
        assert result["tags"] == ["drums", "snare"]

    def test_pad_filename_tags(self, dummy_audio, tmp_path):
        y, sr = dummy_audio
        f = tmp_path / "warm_pad.wav"
        f.touch()
        result = classify_sample(y, sr, 5.0, f)
        assert result["tags"] == ["synth", "pad"]

    def test_riser_filename_tags(self, dummy_audio, tmp_path):
        y, sr = dummy_audio
        f = tmp_path / "big_riser.wav"
        f.touch()
        result = classify_sample(y, sr, 3.0, f)
        assert result["tags"] == ["fx", "riser"]

    def test_bass_no_subcategory(self, dummy_audio, tmp_path):
        y, sr = dummy_audio
        f = tmp_path / "bass_deep.wav"
        f.touch()
        result = classify_sample(y, sr, 1.0, f)
        assert result["tags"] == ["bass"]

    def test_techno_hint_empty_tags_fallback(self, dummy_audio, tmp_path):
        """'techno' is a genre hint with empty tags — should fall through to spectral."""
        y, sr = dummy_audio
        f = tmp_path / "techno.wav"
        f.touch()
        result = classify_sample(y, sr, 0.5, f)
        # Should not be empty — spectral fallback or "unknown"
        assert len(result["tags"]) > 0

    def test_parent_dir_hint(self, dummy_audio, tmp_path):
        d = tmp_path / "kicks"
        d.mkdir()
        f = d / "001.wav"
        f.touch()
        y, sr = dummy_audio
        result = classify_sample(y, sr, 0.2, f)
        # "kick" hint in parent dir name "kicks"
        assert "drums" in result["tags"]

    def test_loop_tag_removed_for_oneshot(self, dummy_audio, tmp_path):
        """If spectral analysis assigns 'loop' tag but audio is one-shot, 'loop' removed."""
        y, sr = dummy_audio
        f = tmp_path / "bassline_short.wav"
        f.touch()
        result = classify_sample(y, sr, 0.3, f)
        # bassline -> ["bass", "loop"], but 0.3s should be one-shot
        if result["is_oneshot"]:
            assert "loop" not in result["tags"]

    def test_drum_loop_filename_gets_loop_tag(self, loop_audio, tmp_path):
        """A file with 'drum' and 'loop' in the name gets both tags."""
        y, sr = loop_audio
        f = tmp_path / "drum_loop_128.wav"
        f.touch()
        duration = len(y) / sr
        result = classify_sample(y, sr, duration, f)
        assert "drums" in result["tags"]
        assert "loop" in result["tags"]

    def test_kick_loop_filename_gets_loop_tag(self, loop_audio, tmp_path):
        """A file with 'kick' and 'loop' in the name gets drums, kick, loop."""
        y, sr = loop_audio
        f = tmp_path / "kick_loop.wav"
        f.touch()
        duration = len(y) / sr
        result = classify_sample(y, sr, duration, f)
        assert "drums" in result["tags"]
        assert "kick" in result["tags"]
        assert "loop" in result["tags"]

    def test_loop_in_parent_dir(self, loop_audio, tmp_path):
        """'loop' in parent directory name adds the loop tag."""
        d = tmp_path / "drum_loops"
        d.mkdir()
        f = d / "001.wav"
        f.touch()
        y, sr = loop_audio
        duration = len(y) / sr
        result = classify_sample(y, sr, duration, f)
        assert "loop" in result["tags"]

    def test_loop_tag_removed_for_oneshot_filename(self, dummy_audio, tmp_path):
        """'loop' in filename but short audio still removes loop tag if oneshot."""
        y, sr = dummy_audio
        f = tmp_path / "kick_loop.wav"
        f.touch()
        result = classify_sample(y, sr, 0.2, f)
        # Very short = oneshot, so "loop" should be removed
        if result["is_oneshot"]:
            assert "loop" not in result["tags"]


# ── get_file_hash ────────────────────────────────────────────────────

class TestGetFileHash:
    def test_deterministic(self, tmp_path):
        f = tmp_path / "test.wav"
        f.write_bytes(b"x" * 2048)
        assert get_file_hash(f) == get_file_hash(f)

    def test_different_content(self, tmp_path):
        f1 = tmp_path / "a.wav"
        f2 = tmp_path / "b.wav"
        f1.write_bytes(b"x" * 2048)
        f2.write_bytes(b"y" * 2048)
        assert get_file_hash(f1) != get_file_hash(f2)

    def test_small_file(self, tmp_path):
        f = tmp_path / "tiny.wav"
        f.write_bytes(b"abc")
        # Should not crash on files smaller than 1KB
        h = get_file_hash(f)
        assert isinstance(h, str) and len(h) == 12
