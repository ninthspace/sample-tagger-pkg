"""Audio sample analysis and tagging."""

import hashlib
import warnings
from datetime import datetime
from pathlib import Path
from typing import Optional

warnings.filterwarnings("ignore")

AUDIO_EXTENSIONS = {".wav", ".aif", ".aiff", ".mp3", ".flac", ".ogg", ".m4a"}


def get_file_hash(filepath: Path) -> str:
    """Quick hash based on file size and first/last 1KB."""
    size = filepath.stat().st_size
    with open(filepath, "rb") as f:
        first = f.read(1024)
        f.seek(max(0, size - 1024))
        last = f.read(1024)
    return hashlib.md5(f"{size}{first}{last}".encode()).hexdigest()[:12]


def get_audio_hash(y) -> str:
    """Hash decoded PCM float data for content-based duplicate detection."""
    return hashlib.md5(y.tobytes()).hexdigest()


def extract_bpm_from_filename(filepath: Path) -> Optional[float]:
    """Extract BPM from filename if present (e.g., '125_Bass_Loop', 'Loop_125bpm')."""
    import re

    filename = filepath.stem.lower()
    parent = filepath.parent.name.lower()
    text = f"{parent}_{filename}"

    # Common patterns: "125bpm", "125_bpm", "125 bpm", "_125_", "-125-"
    patterns = [
        r'(\d{2,3})\s*bpm',      # "125bpm", "125 bpm"
        r'[_\-](\d{2,3})[_\-]',  # "_125_", "-125-"
        r'^(\d{2,3})[_\-]',      # "125_Bass_Loop"
    ]

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            bpm = int(match.group(1))
            # Sanity check: typical BPM range for electronic music
            if 60 <= bpm <= 200:
                return float(bpm)

    return None


def estimate_key(y, sr) -> Optional[str]:
    """Estimate musical key using chroma features."""
    import librosa
    import numpy as np

    try:
        chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
        chroma_mean = np.mean(chroma, axis=1)
        keys = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
        return keys[int(np.argmax(chroma_mean))]
    except Exception:
        return None


def estimate_tempo(y, sr) -> Optional[float]:
    """Estimate BPM using librosa's beat tracker."""
    import librosa

    try:
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        if hasattr(tempo, "__len__"):
            tempo = tempo[0]
        return round(float(tempo), 1)
    except Exception:
        return None


def classify_sample(y, sr, duration: float, filepath: Path) -> dict:
    """Classify sample type based on spectral features and filename hints."""
    import librosa
    import numpy as np

    result = {
        "tags": [],
        "is_loop": False,
        "is_oneshot": False,
    }

    filename_lower = filepath.stem.lower()
    parent_lower = filepath.parent.name.lower()

    filename_hints = {
        # Drums - Kicks
        "kick": ["drums", "kick"], "kik": ["drums", "kick"], "bd": ["drums", "kick"],
        "bassdrum": ["drums", "kick"], "bass_drum": ["drums", "kick"],
        # Drums - Snares
        "snare": ["drums", "snare"], "snr": ["drums", "snare"], "sd": ["drums", "snare"],
        # Drums - Claps
        "clap": ["drums", "clap"], "clp": ["drums", "clap"], "handclap": ["drums", "clap"],
        # Drums - Hihats
        "hihat": ["drums", "hihat"], "hi-hat": ["drums", "hihat"], "hh": ["drums", "hihat"],
        "hat": ["drums", "hihat"], "closed_hat": ["drums", "hihat_closed"],
        "open_hat": ["drums", "hihat_open"], "chh": ["drums", "hihat_closed"],
        "ohh": ["drums", "hihat_open"],
        # Drums - Cymbals
        "cymbal": ["drums", "cymbal"], "cym": ["drums", "cymbal"],
        "crash": ["drums", "crash"], "ride": ["drums", "ride"],
        # Drums - Toms
        "tom": ["drums", "tom"], "lowtom": ["drums", "tom"], "hightom": ["drums", "tom"],
        # Drums - Percussion
        "perc": ["drums", "percussion"], "percussion": ["drums", "percussion"],
        "shaker": ["drums", "shaker"], "conga": ["drums", "conga"],
        "bongo": ["drums", "bongo"], "tambourine": ["drums", "tambourine"],
        "cowbell": ["drums", "cowbell"], "woodblock": ["drums", "woodblock"],
        "clave": ["drums", "clave"], "rim": ["drums", "rimshot"],
        "rimshot": ["drums", "rimshot"], "sidestick": ["drums", "rimshot"],
        # Drums - Other
        "break": ["drums", "break"], "drum": ["drums"],
        "top": ["drums", "tops"], "tops": ["drums", "tops"],
        # Drums - Techno specific
        "click": ["drums", "click"], "zap": ["drums", "zap"],
        "blip": ["drums", "blip"], "snap": ["drums", "snap"],
        # Bass
        "bass": ["bass"], "sub": ["bass", "sub"], "subbass": ["bass", "sub"],
        "808": ["bass", "808"], "bassline": ["bass", "loop"],
        "reese": ["bass", "reese"], "acid": ["bass", "acid"],
        "wobble": ["bass", "wobble"],
        # Synth
        "synth": ["synth"], "lead": ["synth", "lead"],
        "pad": ["synth", "pad"], "arp": ["synth", "arp"], "arpegg": ["synth", "arp"],
        "pluck": ["synth", "pluck"], "stab": ["synth", "stab"],
        "chord": ["synth", "chord"], "chords": ["synth", "chord"],
        "keys": ["synth", "keys"], "piano": ["synth", "piano"],
        "organ": ["synth", "organ"], "string": ["synth", "strings"],
        "brass": ["synth", "brass"], "bell": ["synth", "bell"],
        "mallet": ["synth", "mallet"], "poly": ["synth", "poly"],
        "mono": ["synth", "mono"], "seq": ["synth", "sequence"],
        "sequence": ["synth", "sequence"],
        # Vocals
        "vocal": ["vocal"], "vox": ["vocal"],
        "voice": ["vocal"], "acapella": ["vocal"],
        "spoken": ["vocal", "spoken"], "chop": ["vocal", "chop"],
        "phrase": ["vocal", "phrase"], "adlib": ["vocal", "adlib"],
        "hook": ["vocal", "hook"],
        # FX - Transitions
        "fx": ["fx"], "sfx": ["fx"], "effect": ["fx"],
        "riser": ["fx", "riser"], "rise": ["fx", "riser"],
        "uplifter": ["fx", "riser"], "build": ["fx", "riser"],
        "buildup": ["fx", "riser"],
        "downlifter": ["fx", "downlifter"], "downer": ["fx", "downlifter"],
        "fall": ["fx", "downlifter"], "drop": ["fx", "downlifter"],
        "sweep": ["fx", "sweep"], "filter": ["fx", "sweep"],
        "impact": ["fx", "impact"], "hit": ["fx", "impact"],
        "boom": ["fx", "impact"], "thud": ["fx", "impact"],
        "transition": ["fx", "transition"], "trans": ["fx", "transition"],
        "whoosh": ["fx", "whoosh"], "swish": ["fx", "whoosh"],
        "swell": ["fx", "swell"],
        # FX - Other
        "noise": ["fx", "noise"], "whitenoise": ["fx", "noise"],
        "glitch": ["fx", "glitch"], "stutter": ["fx", "glitch"],
        "bitcrush": ["fx", "glitch"], "distort": ["fx", "distortion"],
        "reverse": ["fx", "reverse"], "rev": ["fx", "reverse"],
        "scrape": ["fx", "scrape"], "scratch": ["fx", "scratch"],
        "laser": ["fx", "laser"], "zapper": ["fx", "laser"],
        "beep": ["fx", "beep"], "bleep": ["fx", "bleep"],
        # Texture / Atmosphere
        "texture": ["texture"], "atmos": ["texture", "atmosphere"],
        "atmosphere": ["texture", "atmosphere"], "ambient": ["texture", "ambient"],
        "drone": ["texture", "drone"], "pad_atmos": ["texture", "atmosphere"],
        "foley": ["texture", "foley"], "field": ["texture", "field_recording"],
        "room": ["texture", "room"], "space": ["texture", "space"],
        "dark": ["texture", "dark"], "cinematic": ["texture", "cinematic"],
        "evolving": ["texture", "evolving"],
        # Techno specific
        "rumble": ["bass", "rumble"], "techno": [],  # genre hint only
        "industrial": ["texture", "industrial"], "machine": ["texture", "machine"],
        "metal": ["texture", "metallic"], "metallic": ["texture", "metallic"],
    }

    # First pass: check tag hints from filename
    matched = False
    for hint, hint_tags in filename_hints.items():
        if hint in filename_lower or hint in parent_lower:
            if hint_tags:
                result["tags"] = list(hint_tags)
                matched = True
            break

    # Add "loop" tag if "loop" appears in filename/path and tags don't already have it
    if "loop" in filename_lower or "loop" in parent_lower:
        if "loop" not in result["tags"]:
            result["tags"].append("loop")

    # Second pass: spectral analysis fallback if no tags found
    if not matched:
        try:
            spectral_centroid = np.mean(librosa.feature.spectral_centroid(y=y, sr=sr))
            zcr = np.mean(librosa.feature.zero_crossing_rate(y))
            rms = librosa.feature.rms(y=y)[0]
            rms_var = np.var(rms) / (np.mean(rms) + 1e-6)
            bandwidth = np.mean(librosa.feature.spectral_bandwidth(y=y, sr=sr))

            if duration < 0.3:
                if spectral_centroid < 500:
                    result["tags"] = ["drums", "kick"]
                elif spectral_centroid > 3000:
                    result["tags"] = ["drums", "hihat"]
                else:
                    result["tags"] = ["drums", "percussion"]
            elif duration < 1.5:
                if spectral_centroid < 400:
                    result["tags"] = ["bass"]
                elif spectral_centroid > 2500 and zcr > 0.1:
                    result["tags"] = ["drums"]
                else:
                    result["tags"] = ["synth"]
            else:
                if rms_var > 0.5:
                    result["tags"] = ["drums", "loop"]
                elif spectral_centroid < 500:
                    result["tags"] = ["bass", "loop"]
                elif bandwidth < 2000 and rms_var < 0.1:
                    result["tags"] = ["texture"]
                else:
                    result["tags"] = ["synth", "loop"]
        except Exception:
            pass

    if not result["tags"]:
        result["tags"] = ["unknown"]

    # Detect one-shot vs loop from AUDIO characteristics
    try:
        onset_env = librosa.onset.onset_strength(y=y, sr=sr)
        onsets = librosa.onset.onset_detect(y=y, sr=sr, onset_envelope=onset_env)
        num_onsets = len(onsets)

        onset_density = num_onsets / max(duration, 0.1)

        rms = librosa.feature.rms(y=y)[0]
        rms_var = np.var(rms) / (np.mean(rms) + 1e-6)

        if num_onsets <= 2:
            result["is_oneshot"] = True
            result["is_loop"] = False
        elif duration > 1.5 and onset_density < 1.5:
            result["is_oneshot"] = True
            result["is_loop"] = False
        elif duration > 1.0 and onset_density >= 2.0 and rms_var > 0.1:
            result["is_oneshot"] = False
            result["is_loop"] = True
        elif duration <= 1.0:
            result["is_oneshot"] = True
            result["is_loop"] = False
        else:
            result["is_loop"] = duration > 2.0
            result["is_oneshot"] = duration <= 2.0

    except Exception:
        result["is_loop"] = duration > 2.0
        result["is_oneshot"] = duration <= 2.0

    # Clear "loop" tag if we determined it's a one-shot
    if result["is_oneshot"] and "loop" in result["tags"]:
        result["tags"].remove("loop")

    return result


def analyse_file(filepath: Path) -> Optional[dict]:
    """Analyse a single audio file and return metadata."""
    import librosa

    try:
        y, sr = librosa.load(filepath, sr=None, mono=True)
        duration = librosa.get_duration(y=y, sr=sr)

        result = {
            "path": str(filepath),
            "filename": filepath.name,
            "folder": filepath.parent.name,
            "duration_sec": round(duration, 3),
            "sample_rate": sr,
            "file_size": filepath.stat().st_size,
        }

        # Run classification FIRST to determine if it's a loop
        result.update(classify_sample(y, sr, duration, filepath))

        # Only estimate BPM for loops (not one-shots) and rhythmic content
        # Skip BPM for pads, textures, fx, atmospheres - it's meaningless
        skip_bpm_tags = {"texture", "fx", "pad", "atmosphere", "ambient", "drone",
                         "riser", "downlifter", "sweep", "swell", "evolving"}

        should_detect_bpm = (
            result.get("is_loop", False) and
            duration > 1.0 and
            not skip_bpm_tags.intersection(result.get("tags", []))
        )

        # BPM: detect from audio, validate against filename
        if should_detect_bpm:
            detected_bpm = estimate_tempo(y, sr)
            filename_bpm = extract_bpm_from_filename(filepath)

            if filename_bpm and detected_bpm:
                ratio = detected_bpm / filename_bpm
                if 0.9 <= ratio <= 1.1:
                    result["bpm"] = detected_bpm
                else:
                    result["bpm"] = filename_bpm
            elif filename_bpm:
                result["bpm"] = filename_bpm
            else:
                result["bpm"] = detected_bpm
        else:
            result["bpm"] = None

        result["key"] = estimate_key(y, sr) if duration > 0.5 else None
        result["audio_hash"] = get_audio_hash(y)

        return result
    except Exception as e:
        return {"path": str(filepath), "filename": filepath.name, "error": str(e)}


def scan_directory(root: Path) -> list[Path]:
    """Recursively find all audio files."""
    audio_files = []
    for ext in AUDIO_EXTENSIONS:
        audio_files.extend(root.rglob(f"*{ext}"))
        audio_files.extend(root.rglob(f"*{ext.upper()}"))
    return sorted(set(audio_files))


def run_analysis(
    directory: Path,
    output: Optional[Path] = None,
    force: bool = False,
    limit: Optional[int] = None,
    progress_callback=None,
) -> tuple[Path, list[tuple[str, str]]]:
    """Run analysis on a directory of samples.

    Returns (db_path, duplicates) where duplicates is a list of
    (new_path, existing_path) pairs with matching audio content.
    """
    from . import database

    db_path = output or (directory / "samples.db")

    audio_files = scan_directory(directory)
    if limit:
        audio_files = audio_files[:limit]

    conn = database.init_db(db_path)
    total = len(audio_files)
    processed = skipped = errors = 0
    duplicates: list[tuple[str, str]] = []

    for i, filepath in enumerate(audio_files):
        path_key = str(filepath)
        file_hash = get_file_hash(filepath)

        if not force:
            existing = database.get_sample(conn, path_key)
            if existing and existing.get("hash") == file_hash:
                skipped += 1
                if progress_callback:
                    progress_callback(i + 1, total, processed, skipped, errors)
                continue

        result = analyse_file(filepath)
        if result:
            result["hash"] = file_hash
            result["analysed_at"] = datetime.now().isoformat()

            # Check for audio content duplicate
            audio_hash = result.get("audio_hash")
            if audio_hash and "error" not in result:
                existing_dup = database.find_by_audio_hash(conn, audio_hash)
                if existing_dup and existing_dup["path"] != path_key:
                    duplicates.append((path_key, existing_dup["path"]))

            database.save_sample(conn, result)
            if "error" in result:
                errors += 1
            else:
                processed += 1

        if progress_callback:
            progress_callback(i + 1, total, processed, skipped, errors)

    database.set_metadata(conn, "total_files", str(database.count_samples(conn)))
    database.set_metadata(conn, "root_directory", str(directory))
    database.set_metadata(conn, "last_updated", datetime.now().isoformat())
    database.close(conn)

    return db_path, duplicates
