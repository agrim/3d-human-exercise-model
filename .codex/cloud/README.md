# Codex Cloud setup

Select both `agrim/3d-human-exercise-model` and `agrim/exercise-markup-language` when creating the environment. This wrapper embeds EML from a separate source checkout; it is not a package-manager dependency or a submodule. V3 fluent authoring uses EML 1.1 with the Python Recipe builder. For V4 playback select EML `v4` at tested revision `58fea8e9270e06ee01591e55fa0509e934d1c779` or a compatible revision with `Program.demonstration`, `eml.ground.preview_fps` and support for `correctiveFormat: 1` in the WebGL player. That distribution includes the same V3 geometry for the OpenGym exporter, fluent recipes and native playback. [Chained recipe workflow](../../V3/README.md#author-a-chained-exercise)

## Installation

Use Python 3.11+ and Git. Allow package-manager downloads. Native mesh fixture work also requires Git LFS and GitHub/LFS network access. Set the saved environment variable `EML_ROOT` to the EML checkout directory. The script also recognizes sibling checkouts named `eml` or `exercise-markup-language`, but that detection does not persist a variable into later tasks.

Run this from this repository as the environment's **Install script**:

```sh
bash .codex/cloud/setup.sh
```

It creates/reuses EML's ignored `.venv` and installs its existing dependency constraints. It leaves Git LFS assets untouched for source-only work. It does not install Apple runtimes, start a login service or publish anything. Dependencies follow EML's current `requirements.txt`; this is not an exact dependency lock.

## Task startup and checks

No service is required for source work. For the environment's **Start skill**, identify the two checkout paths, use EML's `.venv/bin/python` explicitly, and run the checks appropriate to the task. Shell exports made by the install script are not a substitute for the saved `EML_ROOT` environment setting.

Run these in the EML checkout for compiler, registry or exercise changes:

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m eml catalog --samples 17 -o out/catalog-report.json
```

For wrapper-authored recipes, use the same interpreter from the wrapper root:

```sh
PYTHONPATH="$EML_ROOT" "$EML_ROOT/.venv/bin/python" -m eml validate Revision/Review/AnatomyViewer/standing-curl-and-return.json
python3 -m unittest discover -s V3/Tests
```

An optional browser review uses `.venv/bin/python -m viewer` in EML, then checks `http://127.0.0.1:8765/api/catalog` and opens the forwarded viewer in the cloud workspace. Stop any existing instance before starting another. Do not install the macOS login service in Cloud.

## Optional Blender authoring

Use **Blender 5.2.1 LTS** as the authoring environment baseline, matching the local installation checked with `--version` and a headless Python startup on macOS. Full anatomy rebuilds and Linux execution remain separate validation steps. A default operating-system `blender` package may install another release, so select the explicit version and check it before asset work.

Blender is optional for this wrapper's source edits, EML conformance checks and playback of committed buffers. See the [detailed V4 master and rebuild instructions](../../V4/README.md) for the default mesh. The original V3 master remains available for compact builds. Follow the [V3 authoring guide](../../V3/README.md). The sibling EML checkout supplies the rig interface and evaluator. Configure `BLENDER` as the absolute executable path when Blender is outside `PATH`; the macOS app executable is `/Applications/Blender.app/Contents/MacOS/Blender`, while Cloud needs the matching Linux build.

Keep Blender installation and atlas rebuilding out of the default source-only setup. Before changing the Blender version, verify headless startup, load the master with embedded scripts disabled, run the affected rebuild/audit workflow, and review geometry and animation results. Record the exact version used; do not treat a version-string check as a completed rebuild. Exercise motion comes from EML recipes.

## Native validation boundary

The V5 detailed viewer needs the matching EML V5 checkout. Hydrate the detailed mesh and its optional GNM shape archive for native rendering or the detailed web export. The [V5 build guide](../../V5/README.md) covers regenerating the archive offline. Rebuilding it also needs Simple Trainer's separate recipe variants.

```sh
git lfs pull --include="V4/Resources/*.bin,V5/Resources/*.bin" --exclude=""
```

To run the V3 renderer, hydrate its two Git LFS buffers. To edit the master, also hydrate `V3/ExerciseHuman.blend`. From the wrapper root:

```sh
git lfs install --local
git lfs pull --include="Revision/Sources/ExerciseDummy/Resources/indices.bin,Revision/Sources/ExerciseDummy/Resources/vertices.bin" --exclude=""
```

Do not fetch the historical asset archives as an environment default.

This repository uses Metal, Apple `simd`, iOS frameworks and an embedded Apple Python runtime. Linux cannot establish a successful Swift/Metal build, native UI behavior, model framing or physical-device performance. For those tasks follow [the build instructions](../../README.md) on macOS with Xcode, including `Revision/Runtime/bootstrap.sh`, and run the applicable package, iOS integration and UI tests there. Keep shared language changes in EML and V3 surface changes in this branch.

The files here are explicit setup entry points, not an automatically loaded Cloud manifest. Commit and push reviewed changes before creating an environment from GitHub; review, test and publish the environment in the Cloud setup UI. See [the official Cloud environment guide](https://learn.chatgpt.com/docs/environments/cloud-environments).
