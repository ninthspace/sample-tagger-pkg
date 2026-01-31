"""CLI entry points for sample-tagger."""

import argparse
import csv
import sys
from pathlib import Path


def tag():
    """Entry point for sample-tag command."""
    parser = argparse.ArgumentParser(
        description="Analyse and auto-tag audio samples",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  sample-tag /path/to/samples
  sample-tag /path/to/samples --output ./my_library.db
  sample-tag /path/to/samples --csv --force
        """,
    )
    parser.add_argument("directory", type=Path, help="Root directory of samples")
    parser.add_argument("--output", "-o", type=Path, help="Output SQLite database path")
    parser.add_argument("--csv", action="store_true", help="Also export CSV summary")
    parser.add_argument("--force", "-f", action="store_true", help="Re-analyse all files")
    parser.add_argument("--limit", "-l", type=int, help="Limit files to process")

    args = parser.parse_args()

    if not args.directory.exists():
        print(f"Error: Directory not found: {args.directory}")
        sys.exit(1)

    from .analyse import run_analysis
    from . import database

    print(f"🎵 Sample Tagger")
    print(f"   Scanning: {args.directory}")

    db_path = args.output or (args.directory / "samples.db")
    print(f"   Database: {db_path}")

    def progress(current, total, processed, skipped, errors):
        if current % 100 == 0 or current == total:
            pct = current / total * 100
            print(f"   [{pct:5.1f}%] {current}/{total} - {processed} new, {skipped} skipped, {errors} errors")

    print("\n🔍 Analysing samples...")
    result_path, duplicates = run_analysis(
        args.directory,
        output=args.output,
        force=args.force,
        limit=args.limit,
        progress_callback=progress,
    )

    conn = database.load_database(result_path)
    total_samples = database.count_samples(conn)
    print(f"\n✅ Complete! Database saved to: {result_path}")
    print(f"   Total samples: {total_samples}")

    print("\n📊 Tag breakdown:")
    tags = database.get_tags(conn)
    for tag_name, count in tags.items():
        print(f"   {tag_name}: {count}")

    if args.csv:
        csv_path = result_path.with_suffix(".csv")
        samples = database.get_all_samples(conn)
        if samples:
            fieldnames = sorted(set().union(*(s.keys() for s in samples)))
            with open(csv_path, "w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                # Convert tags list to comma-separated string for CSV
                for s in samples:
                    row = dict(s)
                    if "tags" in row:
                        row["tags"] = ", ".join(row["tags"])
                    writer.writerow(row)
            print(f"\n   CSV exported to: {csv_path}")

    if duplicates:
        print(f"\n⚠️  {len(duplicates)} duplicate(s) found (same audio content):")
        for new_path, existing_path in duplicates[:20]:
            print(f"   {Path(new_path).name}")
            print(f"     = {existing_path}")
        if len(duplicates) > 20:
            print(f"   ... and {len(duplicates) - 20} more")

    database.close(conn)

    print(f"\n💡 Run 'sample-browse {result_path}' to explore your library")


def search():
    """Entry point for sample-search command."""
    parser = argparse.ArgumentParser(
        description="Search the sample database",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  sample-search samples.db --tag drums --tag kick
  sample-search samples.db --bpm-min 120 --bpm-max 130
  sample-search samples.db --key Am --loop
  sample-search samples.db -q "techno" --oneshot --limit 20
        """,
    )
    parser.add_argument("database", type=Path, help="Path to samples.db")
    parser.add_argument("--tag", "-t", action="append", dest="tags", help="Filter by tag (repeatable, AND logic)")
    parser.add_argument("--bpm-min", type=float, help="Minimum BPM")
    parser.add_argument("--bpm-max", type=float, help="Maximum BPM")
    parser.add_argument("--key", "-k", help="Filter by key")
    parser.add_argument("--duration-min", type=float, help="Minimum duration (sec)")
    parser.add_argument("--duration-max", type=float, help="Maximum duration (sec)")
    parser.add_argument("--query", "-q", help="Text search in filename/path")
    parser.add_argument("--oneshot", action="store_true", help="One-shots only")
    parser.add_argument("--loop", action="store_true", help="Loops only")
    parser.add_argument("--limit", "-l", type=int, default=50, help="Max results")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show full paths")
    parser.add_argument("--paths-only", "-p", action="store_true", help="Output paths only")
    parser.add_argument("--json", "-j", action="store_true", help="Output as JSON")
    parser.add_argument("--stats", action="store_true", help="Show statistics")

    args = parser.parse_args()

    if not args.database.exists():
        print(f"Error: Database not found: {args.database}")
        print("Run 'sample-tag /path/to/samples' first.")
        sys.exit(1)

    from . import database
    import json

    conn = database.load_database(args.database)

    results = database.search_samples(
        conn,
        tags=args.tags,
        bpm_min=args.bpm_min,
        bpm_max=args.bpm_max,
        key=args.key,
        duration_min=args.duration_min,
        duration_max=args.duration_max,
        query=args.query,
        oneshot_only=args.oneshot,
        loop_only=args.loop,
        limit=args.limit if not args.stats else None,
    )

    if args.json:
        print(json.dumps(results[: args.limit], indent=2))
        database.close(conn)
        return

    if args.paths_only:
        for sample in results[: args.limit]:
            print(sample.get("path", ""))
        database.close(conn)
        return

    if args.stats:
        print(f"Found {len(results)} samples\n")
        tag_counts = {}
        for s in results:
            for t in s.get("tags", []):
                tag_counts[t] = tag_counts.get(t, 0) + 1
        print("Tags:")
        for t, count in sorted(tag_counts.items(), key=lambda x: -x[1]):
            print(f"  {t}: {count}")

        bpms = [s.get("bpm") for s in results if s.get("bpm")]
        if bpms:
            print(f"\nBPM: {min(bpms):.0f} - {max(bpms):.0f} (avg: {sum(bpms)/len(bpms):.0f})")

        keys = [s.get("key") for s in results if s.get("key")]
        if keys:
            key_counts = {}
            for k in keys:
                key_counts[k] = key_counts.get(k, 0) + 1
            print("\nKeys:")
            for k, count in sorted(key_counts.items(), key=lambda x: -x[1])[:5]:
                print(f"  {k}: {count}")
        database.close(conn)
        return

    total = len(results)
    shown = min(total, args.limit)
    print(f"Found {total} samples" + (f" (showing {shown})" if total > shown else ""))
    print()

    for sample in results[: args.limit]:
        sample_tags = sample.get("tags", [])
        tag_str = ", ".join(sample_tags) if sample_tags else "?"

        dur = sample.get("duration_sec", 0)
        dur_str = f"{dur:.1f}s" if dur < 60 else f"{dur/60:.1f}m"

        bpm = sample.get("bpm")
        bpm_str = f"{bpm:.0f}bpm" if bpm else "---"

        key = sample.get("key") or "---"

        name = sample.get("path" if args.verbose else "filename", "?")

        print(f"[{tag_str:<15}] {bpm_str:>7} {key:>3} {dur_str:>6}  {name}")

    database.close(conn)


def browse():
    """Entry point for sample-browse command."""
    parser = argparse.ArgumentParser(description="Browse sample library")
    parser.add_argument("database", type=Path, help="Path to samples.db")

    args = parser.parse_args()

    if not args.database.exists():
        print(f"Error: Database not found: {args.database}")
        print("Run 'sample-tag /path/to/samples' first.")
        sys.exit(1)

    from .tui import run_browser

    run_browser(args.database)


def organise():
    """Entry point for sample-organise command."""
    parser = argparse.ArgumentParser(
        description="Organise samples into folder structure by tags",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  sample-organise samples.db --output ~/Music/Samples-Organised
  sample-organise samples.db --output ./organised --symlink
  sample-organise samples.db --output ./organised --flat
  sample-organise samples.db --output ./organised --tag drums
        """,
    )
    parser.add_argument("database", type=Path, help="Path to samples.db")
    parser.add_argument("--output", "-o", type=Path, required=True, help="Output directory")
    parser.add_argument("--symlink", "-s", action="store_true", help="Create symlinks instead of copies (saves space)")
    parser.add_argument("--flat", "-f", action="store_true", help="Flat structure (first tag only, no subdirectory)")
    parser.add_argument("--tag", "-t", action="append", dest="tags", help="Only organise samples with this tag (repeatable)")
    parser.add_argument("--dry-run", "-n", action="store_true", help="Show what would be done without copying")

    args = parser.parse_args()

    if not args.database.exists():
        print(f"Error: Database not found: {args.database}")
        print("Run 'sample-tag /path/to/samples' first.")
        sys.exit(1)

    import shutil
    from . import database

    conn = database.load_database(args.database)

    if args.tags:
        samples = database.search_samples(conn, tags=args.tags)
    else:
        samples = database.get_all_samples(conn)

    if not samples:
        print("No samples to organise.")
        database.close(conn)
        sys.exit(0)

    print(f"🗂️  Sample Organiser")
    print(f"   Source database: {args.database}")
    print(f"   Output directory: {args.output}")
    print(f"   Mode: {'symlinks' if args.symlink else 'copy'}")
    print(f"   Samples to organise: {len(samples)}")

    if args.dry_run:
        print("\n   [DRY RUN - no files will be copied]\n")

    used_names: dict[Path, set[str]] = {}

    # Load existing destination database if present (for merging)
    dest_db_path = args.output / "samples.db"
    if dest_db_path.exists():
        dest_conn = database.load_database(dest_db_path)
        existing_samples = database.get_all_samples_including_errors(dest_conn)
        existing_hashes = {s.get("audio_hash") for s in existing_samples if s.get("audio_hash")}
        # Pre-populate used_names from existing files
        for sample in existing_samples:
            path = Path(sample.get("path", ""))
            if path.parent not in used_names:
                used_names[path.parent] = set()
            used_names[path.parent].add(path.name)
        print(f"   Merging with existing database ({len(existing_samples)} samples)")
    else:
        dest_conn = None
        existing_hashes = set()

    # Ensure destination database exists
    if dest_conn is None:
        dest_conn = database.init_db(dest_db_path)

    def get_unique_name(dest_dir: Path, filename: str) -> str:
        """Get a unique filename in the destination directory."""
        if dest_dir not in used_names:
            used_names[dest_dir] = set()

        if filename not in used_names[dest_dir]:
            used_names[dest_dir].add(filename)
            return filename

        stem = Path(filename).stem
        suffix = Path(filename).suffix
        counter = 1
        while True:
            new_name = f"{stem}_{counter}{suffix}"
            if new_name not in used_names[dest_dir]:
                used_names[dest_dir].add(new_name)
                return new_name
            counter += 1

    copied = 0
    skipped = 0
    errors = 0
    batch = []

    for i, sample in enumerate(samples):
        src = Path(sample["path"])

        if not src.exists():
            skipped += 1
            continue

        # Skip if this audio content is already in the destination (by audio_hash)
        if sample.get("audio_hash") and sample["audio_hash"] in existing_hashes:
            skipped += 1
            continue

        # Use first tag as primary dir, second as subdir (preserves layout)
        sample_tags = sample.get("tags", [])
        primary = sample_tags[0] if sample_tags else "unknown"
        secondary = sample_tags[1] if len(sample_tags) > 1 else None

        if args.flat or not secondary:
            dest_dir = args.output / primary
        else:
            dest_dir = args.output / primary / secondary

        filename = get_unique_name(dest_dir, sample["filename"])
        dest = dest_dir / filename

        if args.dry_run:
            if (i + 1) <= 10 or (i + 1) == len(samples):
                print(f"   {src.name} -> {dest.relative_to(args.output)}")
            elif (i + 1) == 11:
                print(f"   ... and {len(samples) - 10} more")
            continue

        try:
            dest_dir.mkdir(parents=True, exist_ok=True)

            if args.symlink:
                if dest.exists() or dest.is_symlink():
                    dest.unlink()
                dest.symlink_to(src.resolve())
            else:
                shutil.copy2(src, dest)

            copied += 1

            # Build new sample record with updated path
            new_sample = dict(sample)
            new_sample["path"] = str(dest)
            new_sample["filename"] = filename
            new_sample["folder"] = dest_dir.name
            batch.append(new_sample)

            # Track audio_hash to avoid duplicates within this run
            if sample.get("audio_hash"):
                existing_hashes.add(sample["audio_hash"])

        except Exception as e:
            errors += 1
            if errors <= 5:
                print(f"   Error: {src.name}: {e}")

        if (i + 1) % 500 == 0:
            pct = (i + 1) / len(samples) * 100
            print(f"   [{pct:5.1f}%] {copied} copied, {skipped} skipped, {errors} errors")
            if batch:
                database.save_samples(dest_conn, batch)
                batch = []

    if not args.dry_run:
        # Save remaining batch
        if batch:
            database.save_samples(dest_conn, batch)

        from datetime import datetime
        database.set_metadata(dest_conn, "total_files", str(database.count_samples(dest_conn)))
        database.set_metadata(dest_conn, "root_directory", str(args.output))
        database.set_metadata(dest_conn, "last_updated", datetime.now().isoformat())
        database.set_metadata(dest_conn, "source_database", str(args.database))

        print(f"\n✅ Complete!")
        print(f"   Copied: {copied}")
        print(f"   Skipped: {skipped}")
        print(f"   Errors: {errors}")
        print(f"\n   Organised samples in: {args.output}")
        print(f"   Database: {dest_db_path}")

        print("\n📁 Structure created:")
        tag_counts = {}
        for sample in samples:
            for t in sample.get("tags", []):
                tag_counts[t] = tag_counts.get(t, 0) + 1
        for t, count in sorted(tag_counts.items(), key=lambda x: -x[1]):
            print(f"   {t}/: {count} files")

        print(f"\n💡 Browse with: sample-browse {dest_db_path}")

    database.close(conn)
    database.close(dest_conn)
