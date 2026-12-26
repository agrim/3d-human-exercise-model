"""Compile the union of Studio and Simple Trainer, keeping variants of a shared ID."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    path.write_text(json.dumps(data, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n")


def sources(eml, trainer):
    studio = [p for directory in ("exercises", "integrations/movekit/recipes", "integrations/studio/recipes")
              for p in sorted((eml / directory).glob("*.json"))]
    versions = {}
    for product, files, count in [
        ("studio", studio, 716),
        ("trainer", sorted((trainer / "exercises").glob("*.json")), 727),
        ("example", [ROOT / "V3/Examples/squat-and-curl.json"], 1),
    ]:
        if len(files) != count or len({f.stem for f in files}) != count:
            raise ValueError(f"Review the {product} inventory. Expected {count} distinct IDs.")
        for path in files:
            doc = read(path)
            if doc["id"] != path.stem:
                raise ValueError(f"ID does not match {path}")
            key = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
            item = versions.setdefault(key, {"id": path.stem, "products": [], "path": path})
            item["products"].append(product)
    return versions


def prepare(eml, kit):
    sys.path.insert(0, str(eml))
    from eml.data import registry

    # Only the isolated compiler worker sees the extra Trainer implements.
    # Never overwrite a Studio definition, copy app recipes into EML or edit a checkout.
    current = registry("1.1")[2]
    if not current.items() <= kit.items():
        raise ValueError("Incompatible equipment definitions")
    current.update(kit)


def compile_one(args):
    from eml import Program, load
    from eml.ground import preview_fps
    from eml.retime import fingerprint
    from eml.baked import MUSCLES

    name, source, destination = args
    program = Program(load(source))
    if any(program.repeat.get("travel", [])):
        raise ValueError(f"{source}: travelling repetitions require a multi-cycle mask")
    outputs = {}
    for rate in sorted({preview_fps(program, base) for base in (12, 16)}):
        clip = program.demonstration(rate, strict=True, surface=True)
        if (not clip.get("surfaceKey") or any(f["diagnostics"] for f in clip["frames"])
                or len(clip["joints"]) != 51 or len(clip["frames"]) > 3600):
            raise ValueError(f"Invalid {rate} Hz clip for {source}")
        file = f"{name}-{rate}.json"
        outputs[rate] = dict(file=file, frames=len(clip["frames"]), key=clip["surfaceKey"])
        write(destination / file, clip)
    return name, dict(clips=outputs, calibrated=fingerprint(program) in MUSCLES)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eml", type=Path, default=ROOT.parent / "eml")
    parser.add_argument("--trainer", type=Path, required=True, help="Path to Simple Trainer checkout")
    parser.add_argument("--out", type=Path, required=True, help="Fresh local working directory")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    trainer = args.trainer / "Vendor/EML/Standard"
    versions = sources(args.eml, trainer)
    kit = read(trainer / "library/equipment.json")
    destination = args.out / "clips"
    destination.mkdir(parents=True, exist_ok=False)
    write(args.out / "equipment.json", kit)
    jobs = [(key, value.pop("path"), destination) for key, value in versions.items()]
    with ProcessPoolExecutor(max_workers=args.jobs, initializer=prepare, initargs=(args.eml, kit)) as pool:
        for i, (name, result) in enumerate(pool.map(compile_one, jobs, chunksize=2), 1):
            versions[name].update(result)
            if i % 50 == 0:
                print(i, "of", len(jobs), flush=True)
    write(args.out / "catalog.json", versions)
    for product in ("studio", "trainer", "example"):
        entries = [v for v in versions.values() if product in v["products"]]
        print(product, len(entries), "recipes,", sum(v["calibrated"] for v in entries),
              "muscle profiles,", sum(next(iter(v["clips"].values()))["frames"] for v in entries),
              "native poses")


if __name__ == "__main__":
    main()
