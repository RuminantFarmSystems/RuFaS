"""Generate isolated RuFaS inputs from a CSV. Python standard library only.

Example (from the RuFaS repository root):
  python helpful_scripts/rufas_scenario_generator/generator.py --csv helpful_scripts/rufas_scenario_generator/Ammonia_RuFaS_experimental_runs_20261216b.csv --repo . --out rufas_inputs_generated --dry-run

Original templates are read only. No hashes or version suffixes appear in filenames.
A descriptive filename collision with different content is an error.
"""

import argparse
import csv
import json
import math
import re
import shutil
import tempfile
from pathlib import Path

# Spreadsheet logical file names -> metadata['files'] keys.
METADATA_KEYS = {
    "config": "config",
    "Animal": "animal",
    "Feed": "feed",
    "Manure": "manure_management",
    "Manure_configs": "manure_management",
    "Manure_connections": "manure_processor_connection",
    "Weather": "weather",
}

# Human-readable abbreviations for the specific research inputs.
PROPERTY_CODES = {
    "manure_ph": "ph",
    "barn_temperature": "bt",
    "air_temperature": "at",
    "bedding_name": "bedding",
    "bedding_mass_per_day": "rr",
    "intake_value": "dmi",
    "storage_time_period": "st",
    "cover": "cover",
}


def fail(message):
    raise ValueError(message)


def read_json(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def json_bytes(value):
    # Preserve insertion order, including the familiar RuFaS task field order.
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def relative_path(text):
    path = Path(text.replace("\\", "/"))
    if not text or path.is_absolute() or ".." in path.parts or ":" in text:
        fail(f"Unsafe or empty relative path: {text!r}")
    return path


def find_source(repo, name, parent=None, metadata_template=False):
    """Look up paths relative to repo, or replacement basename beside original."""
    path = relative_path(name)
    candidates = []
    if parent is not None and len(path.parts) == 1:
        candidates.append(parent / path)
    if metadata_template and len(path.parts) == 1:
        candidates.append(repo / "input" / "metadata" / path)
    candidates.append(repo / path)
    for candidate in list(candidates):
        if not candidate.suffix:
            candidates.append(candidate.with_suffix(".json"))
    for candidate in candidates:
        if candidate.is_file():
            resolved = candidate.resolve()
            if not resolved.is_relative_to(repo.resolve()):
                fail(f"Input outside repository: {candidate}")
            return resolved
    fail(f"Input file not found: {name}; checked {[str(c) for c in candidates]}")


def metadata_entry(metadata, key):
    entry = metadata.get("files", {}).get(key)
    if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
        fail(f"Metadata must contain files.{key}.path")
    return entry


def value_from_csv(raw, previous):
    """Respect original JSON types, but allow fractional replacements of integers."""
    if isinstance(previous, bool):
        if raw.lower() not in ("true", "false"):
            fail(f"Expected boolean, got {raw!r}")
        return raw.lower() == "true"
    if previous is None:
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw
    if isinstance(previous, (int, float)):
        try:
            number = float(raw)
        except ValueError:
            fail(f"Expected number, got {raw!r}")
        if not math.isfinite(number):
            fail(f"Expected finite number, got {raw!r}")
        if isinstance(previous, int) and number.is_integer():
            return int(number)
        return number
    if isinstance(previous, str):
        return raw
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        fail(f"Expected JSON for {type(previous).__name__}, got {raw!r}")
    if type(value) is not type(previous):
        fail(f"Expected {type(previous).__name__}, got {type(value).__name__}")
    return value


def apply_edit(document, tokens, raw, case, header, audit):
    """Update dict keys, numeric list indices, or every list item via *."""
    def visit(node, remaining, resolved):
        if not remaining:
            fail(f"Empty JSON address: {header}")
        token, *rest = remaining
        if token == "*":
            if not isinstance(node, list) or not node or not rest:
                fail(f"Wildcard requires a nonempty list and child path: {header}")
            for index, child in enumerate(node):
                visit(child, rest, resolved + [str(index)])
            return
        if isinstance(node, list):
            if not token.isdecimal() or int(token) >= len(node):
                fail(f"Invalid list index {token} in {header}")
            key = int(token)
        elif isinstance(node, dict):
            if token not in node:
                fail(f"Missing key {token} in {header}")
            key = token
        else:
            fail(f"Cannot traverse scalar in {header}")
        if rest:
            visit(node[key], rest, resolved + [token])
        else:
            old = node[key]
            new = value_from_csv(raw, old)
            node[key] = new
            audit.append({"case_id": case, "instruction": header,
                          "resolved_path": "/".join(resolved + [token]),
                          "old_value": json.dumps(old, ensure_ascii=False),
                          "new_value": json.dumps(new, ensure_ascii=False)})
    visit(document, tokens, [])


def readable(text):
    """Use only safe characters in filenames; never silently erase a value."""
    result = re.sub(r"[^a-zA-Z0-9]+", "_", str(text).strip().lower()).strip("_")
    if not result:
        fail(f"Cannot create readable filename code from {text!r}")
    return result


def number_code(raw, scale=1):
    number = float(raw)
    if not math.isfinite(number):
        fail(f"Invalid numeric filename value: {raw}")
    scaled = number * scale
    if abs(scaled - round(scaled)) < 1e-8:
        integer = round(scaled)
        return ("m" if integer < 0 else "") + f"{abs(integer):02d}"
    # Use 'p' as a visible decimal separator (e.g. 1.25 -> 1p25).
    return ("m" if scaled < 0 else "") + format(abs(scaled), ".8g").replace(".", "p")


def edit_code(tokens, raw):
    """Describe an explicitly supplied edit; include context for unfamiliar paths."""
    leaf = tokens[-1]
    if leaf == "bedding_name":
        return readable(raw)
    if leaf == "bedding_mass_per_day":
        return "rr" + number_code(raw, 100).zfill(3)
    if leaf == "manure_ph":
        return "ph" + number_code(raw, 10)
    if leaf in ("barn_temperature", "air_temperature", "intake_value", "storage_time_period"):
        return PROPERTY_CODES[leaf] + number_code(raw)
    if leaf == "cover":
        return "cover" + readable(raw)
    # Generic fallback includes the JSON address so unrelated properties are distinct.
    path = "_".join(t for t in tokens if t != "*")
    return readable(path) + "_" + readable(raw)


def filename_for(key, selected, edits):
    """Source filename plus codes for CSV edits only. No default, hash, or v2."""
    parts = [readable(key), readable(selected.stem)]
    # Put bedding name before replacement rate, regardless of CSV column order.
    ordered = sorted(edits, key=lambda edit: (0 if edit[1][-1] == "bedding_name" else
                                               1 if edit[1][-1] == "bedding_mass_per_day" else 2))
    for _header, tokens, raw in ordered:
        code = edit_code(tokens, raw)
        if code not in parts:
            parts.append(code)
    return "_".join(parts) + selected.suffix.lower()


def csv_rows(csv_path):
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or "case_id" not in reader.fieldnames:
            fail("CSV requires case_id column")
        seen = set()
        for line, row in enumerate(reader, 2):
            case = (row.get("case_id") or "").strip()
            if not case or case.lower() == "case_id":
                continue
            if not re.fullmatch(r"[A-Za-z0-9_-]+", case):
                fail(f"Row {line}: invalid case_id {case!r}")
            if case in seen:
                fail(f"Row {line}: duplicate case_id {case}")
            seen.add(case)
            yield line, case, {key: (val or "").strip() for key, val in row.items() if key}


def generate(csv_path, repo, out, dry_run=False, overwrite=False, runs=10):
    repo = repo.resolve()
    if not repo.is_dir():
        fail(f"Repository not found: {repo}")
    output_rel = relative_path(out)
    destination = (repo / output_rel).resolve()
    if not destination.is_relative_to(repo) or destination == repo:
        fail("Output must be a subdirectory of the repository")
    if destination.is_relative_to(repo / "input"):
        fail("Output cannot be inside the original input/ directory")
    if destination.exists() and not overwrite:
        fail(f"Output already exists: {destination}; choose another --out or use --overwrite")
    if runs < 1:
        fail("--runs must be positive")
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".rufas_stage_", dir=destination.parent))
    tasks, manifest, audit = [], [], []
    by_name = {}       # (logical key, filename) -> (bytes, first case)
    by_content = {}    # (logical key, bytes) -> relative path
    try:
        for line, case, row in csv_rows(csv_path):
            try:
                template_name = row.get("RUFAS_metadata_template", "")
                if not template_name:
                    fail("Missing RUFAS_metadata_template")
                template = find_source(repo, template_name, metadata_template=True)
                metadata = read_json(template)
                overrides, edits = {}, {}
                for header, raw in row.items():
                    if not header.startswith("RUFAS.") or not raw:
                        continue
                    parts = header.split(".")
                    if len(parts) == 2 and parts[1].endswith("_file"):
                        logical = parts[1][:-5]
                        if logical not in METADATA_KEYS:
                            fail(f"Unknown file override {header}")
                        key = METADATA_KEYS[logical]
                        if key in overrides and overrides[key] != raw:
                            fail(f"Conflicting overrides for files.{key}")
                        overrides[key] = raw
                    elif len(parts) == 3 and parts[1] == "metadata" and parts[2].endswith("_file"):
                        logical = parts[2][:-5]
                        if logical not in METADATA_KEYS:
                            fail(f"Unknown metadata override {header}")
                        key = METADATA_KEYS[logical]
                        if key in overrides and overrides[key] != raw:
                            fail(f"Conflicting overrides for files.{key}")
                        overrides[key] = raw
                    elif len(parts) >= 3 and parts[1] in METADATA_KEYS:
                        key = METADATA_KEYS[parts[1]]
                        edits.setdefault(key, []).append((header, parts[2:], raw))
                    else:
                        fail(f"Unsupported instruction {header}")

                for key in sorted(set(overrides) | set(edits)):
                    entry = metadata_entry(metadata, key)
                    original = find_source(repo, entry["path"])
                    selected = find_source(repo, overrides[key], original.parent) if key in overrides else original
                    instructions = edits.get(key, [])
                    if instructions and selected.suffix.lower() != ".json":
                        fail(f"Cannot edit non-JSON file: {selected}")
                    if selected.suffix.lower() == ".json":
                        document = read_json(selected)
                        for header, tokens, raw in instructions:
                            apply_edit(document, tokens, raw, case, header, audit)
                        data = json_bytes(document)
                    else:
                        data = selected.read_bytes()

                    # Identical content is reused. Different content with the same
                    # descriptive name is a hard failure, never _v2.
                    content_id = (key, data)
                    if content_id in by_content:
                        rel = by_content[content_id]
                    else:
                        name = filename_for(key, selected, instructions)
                        name_id = (key, name.casefold())
                        if name_id in by_name and by_name[name_id][0] != data:
                            first = by_name[name_id][1]
                            fail(f"DESCRIPTIVE FILENAME COLLISION: {name} differs between "
                                 f"cases {first} and {case}. Add a meaningful code to filename_for/edit_code.")
                        rel = Path("data") / key / name
                        target = stage / rel
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(data)
                        by_name[name_id] = (data, case)
                        by_content[content_id] = rel
                    old_path = entry["path"]
                    entry["path"] = (output_rel / rel).as_posix()
                    audit.append({"case_id": case, "instruction": f"files.{key}.path",
                                  "resolved_path": f"files/{key}/path",
                                  "old_value": json.dumps(old_path),
                                  "new_value": json.dumps(entry["path"])})

                meta_rel = Path("metadata") / f"{case}_metadata.json"
                (stage / "metadata").mkdir(exist_ok=True)
                (stage / meta_rel).write_bytes(json_bytes(metadata))
                tasks.append({
                    "task_type": "SIMULATION_MULTI_RUN",
                    "input_root": repo.as_posix() + "/",
                    "metadata_file_path": (output_rel / meta_rel).as_posix(),
                    "output_prefix": case,
                    "multi_run_counts": runs,
                    "log_verbosity": "errors",
                    "exclude_info_maps": False,
                    "cross_validation_file_paths": [],
                })
                manifest.append({"case_id": case, "csv_row": line,
                                 "metadata": (output_rel / meta_rel).as_posix(),
                                 "modified_components": sorted(set(overrides) | set(edits))})
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
                fail(f"case {case} CSV row {line}: {error}")
        if not tasks:
            fail("No scenario rows found")
        (stage / "task.json").write_bytes(json_bytes({"parallel_workers": 4, "tasks": tasks}))
        (stage / "manifest.json").write_bytes(json_bytes(manifest))
        with (stage / "audit.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["case_id", "instruction", "resolved_path",
                                                        "old_value", "new_value"])
            writer.writeheader()
            writer.writerows(audit)
        if dry_run:
            print(f"DRY RUN OK: validated {len(tasks)} scenarios, {len(by_content)} generated component files")
            return
        if destination.exists():
            backup = destination.with_name(destination.name + ".previous")
            if backup.exists():
                fail(f"Backup already exists: {backup}; remove it manually before overwriting")
            destination.rename(backup)
            try:
                stage.rename(destination)
            except Exception:
                backup.rename(destination)
                raise
            shutil.rmtree(backup)
        else:
            stage.rename(destination)
        print(f"Generated {len(tasks)} scenarios in {destination}")
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--out", default="rufas_inputs_generated")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    try:
        generate(args.csv, args.repo, args.out, args.dry_run, args.overwrite, args.runs)
    except (ValueError, OSError) as error:
        parser.exit(1, f"ERROR: {error}\n")


if __name__ == "__main__":
    main()
