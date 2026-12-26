"""Build and verify one optional V5 surface archive for the two preview grids."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile
import zlib

import numpy as np

from contacts import Envelope, compile_kernel, read
from transfer import HERE, VERTICES, INDICES, hem, verify


def start(work, kernel):
    global engine
    engine = Envelope(work, kernel)


def measure(entry):
    margin = engine.measure(entry)
    # A sharp change of support distance across a thin face can invert it.
    # Widen the fade only when needed, always leaving the fixed band intact.
    for fade in (.128, .160, .200, .240, .300):
        mask = engine.mask(margin, fade)
        area = engine.orientation(mask)
        if area >= .18:
            break
    else:
        raise ValueError(f"Unsafe surface for {entry['id']}")
    applied = engine.length * (mask / 65535.)
    changed = mask > 0
    if not changed.any():
        raise ValueError(f"No remaining displacement for {entry['id']}")
    return (mask.tobytes(), {
        "activeSlots": int(changed.sum()),
        "fadeMM": int(fade * 1000),
        "minOrientationRatio": round(area, 6),
        "retained": round(float(np.linalg.norm(applied) / np.linalg.norm(engine.length)), 5),
        "peakMM": round(float(applied.max() * 1500), 4),
        "clearanceBoundMM": round(float(np.min((margin - 1.5 * applied)[changed]) * 1000), 4),
    })


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bake(work, out, report, kernel, jobs):
    catalog = read(work / "catalog.json")
    engine = Envelope(work, kernel)
    slots = len(engine.first)
    if slots > 65535 or not slots:
        raise ValueError("Invalid slot count")
    # Slot zero leaves the vertex unchanged. Welded material boundaries
    # share the same displacement, clearance and normal adjustment.
    mapping = np.zeros(hem.COUNT, dtype="<u2")
    mapping[engine.active] = engine.inverse + 1
    basis = engine.mode[engine.active[engine.first]]
    binary = bytearray(mapping.tobytes() + basis.tobytes())
    ranges, masks, by_key, evidence = [], {}, {}, []
    with ProcessPoolExecutor(max_workers=jobs, initializer=start, initargs=(work, kernel)) as pool:
        for doc, (mask, stats) in zip(catalog, pool.map(measure, catalog.values(), chunksize=2)):
            entry = catalog[doc]
            if mask not in masks:
                masks[mask] = len(ranges)
                compressed = zlib.compress(mask, level=9)
                ranges.append([len(binary), len(compressed)])
                binary.extend(compressed)
            for clip in entry["clips"].values():
                if by_key.setdefault(clip["key"], masks[mask]) != masks[mask]:
                    raise ValueError("A surface key refers to two different masks")
            evidence.append(dict(id=entry["id"], products=entry["products"], mask=masks[mask],
                                 source=doc, calibrated=entry["calibrated"],
                                 grids={r: c["frames"] for r, c in entry["clips"].items()}, **stats))
            if len(evidence) % 50 == 0:
                print("swept", len(evidence), "exercises,", len(masks), "distinct masks", flush=True)
    for row in evidence:
        if row["clearanceBoundMM"] < 12 or row["peakMM"] < 1:
            raise ValueError(f"Review shape for {row['id']}")
    manifest = dict(format=1, vertexCount=hem.COUNT, indexCount=hem.MODEL["indexCount"],
                    vertexSHA256=VERTICES, indexSHA256=INDICES, dataSHA256=digest(binary),
                    slotCount=slots, ranges=ranges, keys=by_key)
    out.mkdir(exist_ok=True, parents=True)
    (out / "surface.bin").write_bytes(binary)
    (out / "surface.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    evidence.sort(key=lambda r: (r["id"], r["products"]))
    rows = (json.dumps(row, sort_keys=True) for row in evidence)
    report.write_text("[\n  " + ",\n  ".join(rows) + "\n]\n")
    print(len(binary), "bytes,", len(by_key), "clip keys,", len(masks), "masks, minimum area ratio",
          min(row["minOrientationRatio"] for row in evidence),
          "minimum retained", min(row["retained"] for row in evidence))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="The catalog.py directory containing mode.i16")
    parser.add_argument("--out", type=Path, default=HERE / "Resources")
    parser.add_argument("--report", type=Path, default=HERE / "coverage.json")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    verify(hem.ROOT / "vertices.bin", VERTICES)
    verify(hem.ROOT / "indices.bin", INDICES)
    verify(args.work / "mode.i16", "b862f693eb3014c36e29c77698f2aab3a6591d5c40abdf6593c66d009674a4c5")
    with tempfile.TemporaryDirectory() as folder:
        kernel = Path(folder) / "sweep.so"
        compile_kernel(kernel)
        bake(args.work, args.out, args.report, kernel, args.jobs)


if __name__ == "__main__":
    main()
