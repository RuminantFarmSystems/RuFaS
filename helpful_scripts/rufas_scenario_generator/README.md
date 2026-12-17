# RuFaS CSV scenario generator (v0.2, standard library only)

This intentionally small version contains **one Python script**, a README, and tests. No `pip install` is needed. It reads the supplied CSV's current `RUFAS.*` columns, not the older Excel headers.

## Install location

Put this folder under `RuFaS/helpful_scripts/rufas_scenario_generator/`. Keep original `RuFaS/input/` unchanged. Generated inputs go in a *new* directory outside `input/`, for example `RuFaS/ammonia_generated_test/`.

## Commands (run from RuFaS repository root)

```bash
python helpful_scripts/rufas_scenario_generator/generator.py --csv helpful_scripts/rufas_scenario_generator/Ammonia_RuFaS_experimental_runs_20261216b.csv --repo . --out ammonia_generated_test --dry-run
python helpful_scripts/rufas_scenario_generator/generator.py --csv helpful_scripts/rufas_scenario_generator/Ammonia_RuFaS_experimental_runs_20261216b.csv --repo . --out ammonia_generated_test
python helpful_scripts/rufas_scenario_generator/test_generator.py
```

## What it does

- A nonblank `case_id` is a scenario; blank and repeated `case_id` header rows are ignored. Optional `RUFAS.include=no` excludes a row.
- `RUFAS_metadata_template` selects the original metadata JSON (extension optional).
- `RUFAS.<Name>_file` or `RUFAS.metadata.<Name>_file` chooses the **source** file referenced by metadata. These choices are applied **before** any content changes.
- `RUFAS.Animal.pen_information.3.pen_type` navigates dictionary keys and zero-based list indices.
- `RUFAS.Animal.bedding_configs.*.bedding_mass_per_day` sets that field in **every** list entry, recording each change individually.
- `RUFAS.config.research_overrides.manure_ph` updates the configuration JSON, **provided the metadata contains a matching config-file reference**. If the configuration is loaded another way in your branch, adapt `FILE_KEYS`/reference handling before use.
- Empty `RUFAS.*` cells mean **no change**, not deletion or zero. Explicit `0` is applied.
- Copies the original `input/` tree into the generated output to keep other dependencies available, then writes only changed component variants to `generated/`. Identical changed content is reused by SHA-256.
- Each case gets a unique metadata file and one `SIMULATION_MULTI_RUN` task with `multi_run_counts=10` by default.
- `tasks.json`, `manifest.json`, and `audit.csv` provide traceability.
- A dry run builds and checks the same output in a temporary folder but publishes nothing. Existing output directories are never overwritten.

## Important first-run checks

1. **Metadata keys:** Inspect your actual metadata file. The `FILE_KEYS` and `ALIASES` dictionaries at the top of `generator.py` must match the keys that reference Animal, Feed, Manure connections, Manure configs, Weather, and research config. This is deliberately not guessed at runtime.
2. **File resolution:** Full repo-relative paths are preferred. Bare filenames work only when they identify exactly one file under `input/`.
3. **Research config:** If `RUFAS.config.*` is supplied, a config file must be referenced by metadata. Otherwise the generator fails, rather than silently ignoring overrides.
4. **JSON structure:** Numeric list indices such as `3` and `1` are zero-based. Missing keys, invalid indices, and type mismatches fail loudly.
5. **Task compatibility:** Verify the generated `input_root` and metadata references against your installed RuFaS branch, then run a single generated case before using all tasks.
6. **Scope:** This is a generator, not a RuFaS simulation or scientific validation. Weather CSVs are copied, not edited. `RUFAS.*` columns must correspond to actual input JSON structures.

### Note on bedding

The `*` wildcard intentionally updates every `bedding_mass_per_day` entry. It does **not** select a bedding type, and does not implement the older `#` keyed-selector syntax. That is your requested simpler behavior for this experiment.

### Safety

This script does not write to the original `input/` directory or GitHub. It refuses to overwrite existing output. It also does not modify RuFaS source code. Run it from a clean research checkout and review the generated audit before launching simulations.
