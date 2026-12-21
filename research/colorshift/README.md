# End-filled post change gate

Run **pnpm benchmark:colorshift:posts** for the latest segmented, continuous and square coupons. **pnpm benchmark:colorshift:posts:watch** repeats that gate on relevant source, reference, settings or candidate changes. Use the Python environment with requirements.txt installed. The older CS2 default remains available below.

The one-shot entry point exits nonzero on rejection. Both modes atomically replace test-results/colorshift-posts/report.json. Byte-identical project contents can reuse the hash-checked, qualified archive slice. A changed export needs a matching supplied slice or a fresh local slice. Original ZIP timestamps do not affect project matching. Example on the Kobra X test machine:

    python scripts/colorshift/bench.py --campaign posts --watch --out test-results/colorshift-posts --slicer /Applications/AnycubicSlicerNext.app/Contents/MacOS/AnycubicSlicerNext

The gate checks the Kobra X profile and material geometry, per-post layer extrusion, wall coverage at both ends of the patch, diffuse front contrast versus the continuous control, and slicer time and material estimates. It reports the slice source and keeps physical results separate. Local thresholds include at least 58% whole-patch wall coverage at ±45°, 57% at the edges, and at least 2% modeled diffuse front improvement. These are regression limits for this fixture. They do not establish optical accuracy on a print.

# Current default: CS2 mixed-color campaign

The default benchmark now builds and tests **CS2 mixed recipes**, not CS1 pure-color faces. Read [CS2 instructions](PRINT-CS2.md). Use `--campaign cs1` to retain the original geometry-only campaign described below. CS1 baselines remain unchanged. The mixed campaign additionally checks actual bottom-to-top face sequences, two-ingredient projected visibility, and each face's deposited material in the first twelve relief layers. Its physical gate compares both directional views with the measured same-recipe ridge controls and rejects views indistinguishable from pure-filament controls. It does not predict optical mixing from the opaque geometry model.

# ColorShift internal regression benchmark v1

This is an executable rejection gate for the **CS1 Kobra X plate generator and its actual exported artifacts**. It is not a finished ColorShift optical simulator. Another implementation can be checked through the same fixture-export adapter (see `--candidate` and `--generator` below).

## Run while editing

From the repository root (Python 3.11 or later):

```sh
python3 -m venv .venv-colorshift
source .venv-colorshift/bin/activate
python -m pip install -r research/colorshift/requirements.txt
python scripts/colorshift/bench.py
python scripts/colorshift/bench.py --watch
```

Windows: activate `.venv-colorshift\Scripts\activate` and use `python` for the commands. The geometry gate is cross-platform. The installed Anycubic executable must be provided for local slicing.

`pnpm benchmark:colorshift`, `pnpm benchmark:colorshift:watch` and `pnpm test:colorshift` are aliases on systems with `python3`. Activate the environment first. Watch mode rebuilds on content changes, prints PASS/REJECT and overwrites the latest report atomically; Ctrl-C stops it. The one-shot command exits nonzero on failure and is the command to use in CI. Watch does not revert edits or block your editor. The evaluated target is the configured generator.

```sh
# Exercise a different implementation through an actual exported CS1 fixture:
python scripts/colorshift/bench.py --candidate /absolute/path/candidate.3mf
# Or provide a generator accepting: settings-directory output-3mf
python scripts/colorshift/bench.py --generator /absolute/path/export_cs1.py --settings research/colorshift/source-settings
# Fresh Kobra X slice, required to pass:
python scripts/colorshift/bench.py --slicer /Applications/AnycubicSlicerNext.app/Contents/MacOS/AnycubicSlicerNext --require-slice
# Evaluate a saved slice, checking its geometry matches the candidate:
python scripts/colorshift/bench.py --candidate /absolute/path/candidate.3mf --sliced /absolute/path/candidate-sliced.3mf --require-slice
```

Reports and generated artifacts go to `test-results/colorshift/` (gitignored), or `--out DIR`. Reports contain source revision, dirty status and diff digest, evaluator/generator/baseline/artifact hashes, numerical measurements, explicit rejection reasons, elapsed time, and separate geometry/slice/physical evidence. Zip timestamps can change the file hash on regeneration; preserve the exact candidate artifact for physical association.

## What rejects a candidate

These are engineering regression tolerances against the reviewed CS1 fixture, not universal physical perceptibility thresholds. There is no single weighted score that can hide one failed requirement behind improvements elsewhere.

| Check | Rejection rule |
|---|---|
| Export contract | Missing/malformed file, invalid tool mapping, nonfinite values, empty build, unsupported units/geometry, resource-budget violation |
| Solids | Open/nonmanifold/inconsistently wound/inverted/degenerate shells, overlapping solid volume, or no face-contact connection to the bed |
| Placement and dimensions | More than 0.02 mm change from CS1; rotations/transforms are evaluated from the real build tree |
| Material consumption | Any tool's source solid volume changes more than 2% (1 mm³ floor) |
| Visibility | More than four percentage points drift in any material's visible fraction for any patch/angle, or >0.5% missing coverage |
| Directionality | Left/right intended material gain at ±45° falls to 25 percentage points or less for any directional patch |
| Print settings | Any exported CS1 settings change requires explicit requalification |
| Slice association | Material/triangle geometry differs between candidate and supplied sliced project, at 0.0001 mm source precision |
| Slice survival | Missing tool in a patch, >one 0.08 mm layer of height change, or >8% change in patch extrusion |
| Print cost | More than 10% increase in predicted grams or time |
| Slicer qualification | Different printer/version/settings or new warnings; required slice missing |
| Required physical evidence | Missing/incomplete/mismatched measurements, failed measured criteria, or fewer than three independent prints |

The geometry evaluator deliberately supports closed **convex prisms extruded along Y**, matching the CS1 construction. It rejects other geometry rather than silently approximating it. Topology/contact tests normalize slicer float32 round-trip coordinates to 0.0001 mm. Face-contact connectivity does not prove mechanical strength, adhesion, or support-free printability of arbitrary overhangs; those are outside this fixture contract.

## What the visibility numbers mean

The evaluator intersects the exported triangles with three interior Y planes per patch. It casts 240 orthographic rays at each of −60°, −45°, −30°, 0°, +30°, +45°, +60° and chooses the frontmost surface, including geometric self-occlusion. It measures the central 12 mm of each 24 mm patch to avoid mixing neighboring patches. The report averages the three slices. Sampling is deterministic; tiny localized defects between sampled planes can escape visibility sampling, which is why volume/topology and sliced checks also exist.

Each angle reports five fractions: **cyan, magenta, yellow, black, uncovered**. This is an **opaque-material visibility upper bound**, not RGB, Lab, Delta-E, or a claim about the translucent CMY print. No scattering, gloss, illumination, material transmission, or bead shape is inferred. In particular T1 and T8 can have identical geometric visibility while printing differently because of the black core. A benchmark that claimed to resolve that from geometry alone would give misleading data.

Example reference results at ±45°: T1 exposes about 97.5% of the intended side's material; shallow T6 exposes about 77.5%. These are model results. The test suite also checks the shallow-ridge result against the independently derived projected-area formula, rather than just comparing the evaluator to itself.

The slicing stage uses Anycubic Slicer Next **2.0.0.3**. It evaluates G-code extrusion segments clipped to each patch (including long backing lines), actual deposited heights and tool IDs. It does not ray-trace deposited bead volumes, detect all toolpath defects, or predict optical leakage. The baseline includes the existing 60 °C bed advisory and the known tip truncation: source maximum 2.60 mm, highest deposited Z 2.36 mm. This accepted limitation is recorded, not treated as perfect geometry preservation.

## Physical gate and calibration path

Use the delivered CS1 plate and its print sheet. For each of **three independently printed plates**, capture T0, T1, T2, T3, T5, T6, T7 and T8 at −45°, 0° and +45°, keeping lighting fixed and locking camera exposure/white balance. T4 is exploratory and optional. Keep the same spools, printer, orientation, process and lighting. Record actual spool/lot IDs. Include a neutral/color reference and retain source captures or instrument files.

For quantitative acceptance, use measured CIELAB from an appropriate instrument or an explicitly documented, calibrated photographic workflow. Uncalibrated phone RGB is useful for screening, not interchangeable with measured Lab. This tool ingests supplied Lab; it does not convert photos or certify that measurements are truthful/calibrated.

Copy `physical-template.json` and fill its provenance. `source_files` entries contain `path` (relative to the JSON) and SHA-256. Each `measurements` entry has:

```json
{"print_id":"plate-1","tile":"T1","angle_deg":-45,"lab":[50,0,0]}
```

The numbers above show the schema only; replace them with measurements. Do not submit example numbers as evidence. Every required print/tile/angle combination must exist exactly once.

```sh
python scripts/colorshift/bench.py --candidate /path/to/exact-printed-export.3mf --physical /path/to/measurements.json --require-physical
```

The provisional measured gate requires each directional patch to show an a*b* chromatic distance ≥10 between −45° and +45°, at least five units above the larger T0/T5 control shift, no directional reversal across prints, and a repeat spread ≤5 units. Brightness L* is deliberately excluded so simple shading cannot satisfy the color-shift criterion. **This metric is not DeltaE00.** The initial strict gate requires all six directional patches; if experiments establish that a subset is the intended product capability, qualify a new explicit policy rather than silently dropping failing rows.

Until actual data exists, reports say `physical: NOT_RUN`. `--require-physical` fails. Synthetic data exists only inside unit tests to exercise gate logic and is never published as print evidence. After the first measurements, fit any angle-dependent material response using separate training samples and reserve held-out plates for validation. This v1 does not yet fit such a model or claim to predict which optical changes improve the print.

## Prevent moving the goalposts

`fixtures/` contains the exact delivered CS1 unsliced and sliced reference projects, numerical baseline and layout. Baseline hashes are checked on every run. There is no automatic baseline-update command. Geometry is measured independently from the exported artifact rather than reading generator-reported scores.

On PRs whose base already contains this system, CI executes the **base-branch evaluator and fixtures** against the candidate generator. A PR cannot gain approval simply by relaxing its own thresholds. The first introduction and push-only runs are explicitly bootstrap runs against the candidate evaluator and need review. Changes to fixture definition, tolerances, dependencies, workflow or physical policy require a separate reviewed requalification with before/after evidence.

GitHub CI runs geometry and fault-injection tests; it does **not** claim to run the proprietary slicer or a physical printer. To enforce merge blocking, a repository administrator must make the `colorshift` job a required status check in the branch rules.

## Validation and provenance

`python -m unittest discover -s scripts/colorshift -p test_bench.py -v` tests known bad exports (swapped materials, flattened relief, open mesh, reversed face, small overlap and floating solids), analytic visibility, reference integrity, stale/missing evidence behavior, cost/feature regressions and measured-data rejection logic. The checks do not use the existing app test-baseline exemptions.

`build_plate.py` and its source settings come from the CS1 plate, itself derived from the CS0 generator (`research/feasibility/cs0/build_cs0.py`). Existing CS0/CS1 print files are not overwritten. The system is intended to cheaply reject regressions before spending filament; only subsequent physical data can establish a useful printed ColorShift effect.

### Sliced bead visibility

The post change gate also reads positive model extrusion from Kobra X G-code and reconstructs bead footprints using commanded filament volume, travel length and layer height. It rejects >1% nominal wall directly visible from above in the center or full patch and <12% visibility of either cool wall ingredient at either 45° side. Exact polygon subtraction is used overhead; the per-tool side gate uses a 0.05 mm grid. The standalone evaluator can project the aggregate side-wall polygon without grid rounding. These are opaque envelope estimates based on extrusion commands. Bead shape, realized width, nozzle registration, gloss and optical transmission are unmeasured.

    python scripts/colorshift/bead_visibility.py cs4 research/colorshift/cs4-print/CS4.3mf research/colorshift/cs4-print/CS4-Kobra-X-sliced.3mf --tiles T0 T1 --step .025 --angles 0 -45 45 --exact-sides

On the archived CS4 finalist slice the nominal cap covered both walls overhead. In the center the projected cool wall occupied 66.0% (T0) and 65.2% (T1) at 45°. Shifting only the cyan tracks by 0.08 mm sideways exposed 2.7% and 4.0% respectively overhead. Combining that offset with a 10% reduction in cap extrusion area exposed 5.1% and 6.2%. The offsets and volume variations are deliberate sensitivity scenarios. No printer error is inferred. Where numerical precision matters, use polygon wall fractions in preference to the sampled-grid approximations. The report includes both.
