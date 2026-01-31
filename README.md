# Sample Tagger

Auto-tag and browse audio sample libraries from the command line. Analyses BPM, musical key, duration, and classifies samples by type (drums, bass, synth, fx, etc.) using filename keywords and spectral analysis. Browse your library in an interactive TUI with audio playback, tag filtering, and bulk editing.

## Screenshots

### Browser

Browse your full sample library with tag filtering, search, and audio playback:

![Sample Browser](docs/screenshots/browser.svg)

### Tag Filtering

Click tags in the sidebar to drill down. Tags use AND logic — selecting "drums" + "kick" shows only samples with both tags:

![Tag Filtering](docs/screenshots/browser_filtered.svg)

### Search

Filter by filename, BPM range, or musical key:

![Search](docs/screenshots/search.svg)

### Tag Editor

Press `t` to edit tags on a single sample, or `T` to bulk-tag all displayed samples:

![Tag Editor](docs/screenshots/tag_editor.svg)

## Installation

Requires Python 3.10+.

```bash
# Clone and install
git clone https://github.com/yourusername/sample-tagger.git
cd sample-tagger
pip install .

# Or install in editable mode for development
pip install -e ".[test]"
```

### System Dependencies

Audio playback requires PortAudio. On macOS:

```bash
brew install portaudio
```

On Ubuntu/Debian:

```bash
sudo apt install portaudio19-dev
```

## Quick Start

```bash
# 1. Analyse your sample library
sample-tag /path/to/samples

# 2. Browse it
sample-browse /path/to/samples/samples.db
```

## Commands

### `sample-tag` — Analyse and tag samples

Scans a directory for audio files, detects BPM, key, duration, and assigns tags. Results are stored in a SQLite database.

```bash
sample-tag /path/to/samples
sample-tag /path/to/samples --output ./my_library.db
sample-tag /path/to/samples --force          # Re-analyse all files
sample-tag /path/to/samples --csv            # Also export CSV summary
sample-tag /path/to/samples --limit 100      # Process first 100 files only
```

**Options:**

| Flag | Description |
|------|-------------|
| `--output`, `-o` | Output database path (default: `samples.db` in source dir) |
| `--csv` | Export a CSV summary alongside the database |
| `--force`, `-f` | Re-analyse all files, even if already in database |
| `--limit`, `-l` | Limit number of files to process |

Duplicate audio is detected by MD5 hash of raw PCM data — renamed copies are identified and reported.

### `sample-browse` — Interactive TUI browser

Opens a full-screen terminal interface for exploring your library with audio playback.

```bash
sample-browse samples.db
```

**Keyboard shortcuts:**

| Key | Action |
|-----|--------|
| `Space` | Play/stop selected sample |
| `Enter` | Play selected sample |
| `a` | Toggle autoplay (plays samples as you browse) |
| `t` | Edit tags on highlighted sample |
| `T` | Bulk edit tags on all displayed samples |
| `c` | Copy file path to clipboard |
| `o` | Open containing folder in Finder/file manager |
| `/` | Focus the search input |
| `r` | Reload database |
| `Escape` | Clear all filters |
| `q` | Quit |

**Tag sidebar:** Click or press Space on tags to toggle them. Active tags filter with AND logic. The sidebar updates counts to show how many samples match your current selection.

**Filters:** Type in the search box to filter by filename. Use the BPM field with a range (`120-130`) or exact value (`128`). Use the Key field for musical key filtering (`C`, `Am`, etc.).

**Tag editing:** Press `t` to open a modal for the highlighted sample — it shows current tags and lets you add/remove. Press `T` to bulk-edit all samples currently shown in the table. Both inputs accept comma-separated tag names.

### `sample-search` — CLI search

Search and filter from the command line. Useful for scripting and piping results.

```bash
sample-search samples.db --tag drums --tag kick
sample-search samples.db --bpm-min 120 --bpm-max 130
sample-search samples.db --key Am --loop
sample-search samples.db -q "techno" --oneshot --limit 20
sample-search samples.db --paths-only | xargs -I{} cp {} ./selection/
sample-search samples.db --tag bass --json
sample-search samples.db --tag drums --stats
```

**Options:**

| Flag | Description |
|------|-------------|
| `--tag`, `-t` | Filter by tag (repeatable, AND logic) |
| `--bpm-min` / `--bpm-max` | BPM range filter |
| `--key`, `-k` | Musical key filter |
| `--duration-min` / `--duration-max` | Duration range (seconds) |
| `--query`, `-q` | Text search in filename/path |
| `--oneshot` | One-shots only |
| `--loop` | Loops only |
| `--limit`, `-l` | Max results (default: 50) |
| `--verbose`, `-v` | Show full paths |
| `--paths-only`, `-p` | Output paths only (for piping) |
| `--json`, `-j` | Output as JSON |
| `--stats` | Show tag/BPM/key statistics |

### `sample-organise` — Reorganise into folders

Copies or symlinks samples into a tag-based folder structure.

```bash
sample-organise samples.db --output ~/Music/Organised
sample-organise samples.db --output ./organised --symlink   # Save disk space
sample-organise samples.db --output ./organised --flat       # No subdirectories
sample-organise samples.db --output ./organised --tag drums  # Only drums
sample-organise samples.db --output ./organised --dry-run    # Preview only
```

**Options:**

| Flag | Description |
|------|-------------|
| `--output`, `-o` | Output directory (required) |
| `--symlink`, `-s` | Create symlinks instead of copies |
| `--flat`, `-f` | Flat structure (primary tag only, no subtag subdirectory) |
| `--tag`, `-t` | Only organise samples with this tag (repeatable) |
| `--dry-run`, `-n` | Preview without copying |

The output directory gets its own `samples.db`, so you can browse the organised library directly. Running organise again merges into the existing output, skipping duplicates.

## How Classification Works

Sample Tagger uses a two-stage approach:

1. **Filename keywords** — Checked first. A comprehensive dictionary maps common terms (`kick`, `snr`, `hat`, `pad`, `riser`, `fx`, `303`, etc.) to tags. This is fast and accurate for well-named samples.

2. **Spectral analysis** — Falls back to audio features when the filename isn't descriptive. Uses spectral centroid, zero-crossing rate, RMS energy, and spectral bandwidth to classify sounds.

**BPM detection** uses librosa's beat tracker, validated against any BPM hint found in the filename (must be within 10%).

**Key detection** uses chroma CQT features to identify the dominant pitch class.

**Oneshot vs loop** classification uses onset density and RMS variance — loops have steady energy and regular onsets.

## Supported Formats

`.wav`, `.aif`, `.aiff`, `.mp3`, `.flac`, `.ogg`, `.m4a`

## Database Schema

The SQLite database uses a many-to-many tags system:

- **samples** — One row per audio file (path, filename, folder, duration, sample rate, file size, BPM, key, loop/oneshot flags, file hash, audio hash)
- **tags** — Unique tag names (case-insensitive)
- **sample_tags** — Junction table linking samples to tags
- **metadata** — Key-value store for database config

Databases created with an older version (v1, using category/subcategory columns) are automatically migrated to the tags system on first open.

## Claude Code Skill

Sample Tagger includes a [Claude Code](https://claude.ai/code) skill that lets Claude help you search and manage your sample library conversationally. When the skill is installed, you can ask things like:

- "find kicks around 128bpm"
- "show me pads in A minor"
- "organise my drums into folders"
- "how many bass sounds do I have?"

Claude translates natural language into the appropriate `sample-search`, `sample-browse`, or `sample-organise` commands.

### Installing the skill

Copy the skill into your Claude Code skills folder:

```bash
mkdir -p ~/.claude/skills/sample-tagger/assets
cp skills/SKILL.md ~/.claude/skills/sample-tagger/
cp -r . ~/.claude/skills/sample-tagger/assets/sample-tagger-pkg/
```

The skill definition is in `skills/SKILL.md`. See the [Claude Code docs](https://docs.anthropic.com/en/docs/claude-code) for more on custom skills.

## Development

```bash
# Install with test dependencies
pip install -e ".[test]"

# Run tests
pytest

# Regenerate screenshots
python scripts/take_screenshots.py
```

## License

MIT
