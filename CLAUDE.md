# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Sample Tagger is a Python CLI tool that auto-tags and browses audio sample libraries. It detects BPM, musical key, duration, and classifies samples using a flat many-to-many tags system (drums, kick, bass, synth, pad, fx, riser, etc.). Uses librosa for audio analysis, Textual for the TUI browser, and SQLite for storage.

## Commands

```bash
# Install (editable for development)
pip install -e .

# CLI entry points
sample-tag /path/to/samples              # Analyse and create database
sample-search samples.db [options]        # CLI search with filters
sample-browse samples.db                  # Interactive TUI browser
sample-organise samples.db --output /path # Reorganise into folders
```

No test suite or linter is configured.

## Architecture

All source is in `src/sample_tagger/` with four modules following a pipeline: analyse → store → search/browse.

- **cli.py** — Four entry point functions (`tag`, `search`, `browse`, `organise`) wired via `[project.scripts]` in pyproject.toml. Each parses args with argparse. Search and organise use `--tag`/`-t` (repeatable, AND logic).
- **analyse.py** — Audio analysis pipeline. `classify_sample()` first tries filename keyword matching against a comprehensive dictionary, then falls back to spectral analysis (centroid, zero-crossing rate, RMS, bandwidth). Returns `{"tags": ["drums", "kick"], ...}`. Oneshot vs loop detection uses onset density + RMS variance. BPM detection uses librosa's beat tracker with filename hint validation (±10%). Key detection uses chroma CQT features.
- **database.py** — SQLite abstraction. `samples` table (14 columns, path as PK), `tags` table (id, name UNIQUE COLLATE NOCASE), `sample_tags` junction table (many-to-many). `metadata` table for key-value config. Auto-migrates v1 databases (category/subcategory columns) to v2 (tags) on open. `search_samples()` uses AND-logic tag filtering via `HAVING COUNT(DISTINCT t.id) = ?`. `_attach_tags_bulk()` avoids N+1 queries.
- **tui.py** — Textual app (`SampleBrowser`). Flat tag sidebar with `[x]`/`[ ]` multi-select toggle. Lazy-loads samples in batches of 1000. `AudioPlayer` class handles threaded playback via sounddevice with librosa resampling to 44.1kHz.
- **search.py** — Thin backwards-compatibility wrapper around database.py search functions.

## Key Design Decisions

- Flat tags system (many-to-many) instead of category/subcategory hierarchy
- Auto-migration from v1 (category/subcategory) to v2 (tags) on database open
- Duplicate detection uses MD5 hash of raw PCM audio data (`audio_hash`), not filename-based
- Classification prioritises filename keywords over spectral analysis for accuracy
- TUI uses lazy loading (batch_size=1000) for large libraries
- Audio playback resamples everything to 44.1kHz for device compatibility
- Supported formats: .wav, .aif, .aiff, .mp3, .flac, .ogg, .m4a

## Python Requirements

Python 3.10+. Dependencies: librosa, textual, pyperclip, sounddevice, soundfile.
