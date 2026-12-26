"""Decode the shipped archive and audit the detailed body against V4's mesh checks."""

import argparse
import json
from pathlib import Path
import shutil
import tempfile
import zlib

import numpy as np
from scipy.spatial.transform import Rotation

from transfer import HERE, INDICES, VERTICES, hem, verify


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class Surface:
    """Independent reader of the installed file, without the source weights or bake kernel."""

    def __init__(self, folder):
        self.info = info = read(folder / "surface.json")
        verify(hem.ROOT / "vertices.bin", VERTICES)
        verify(hem.ROOT / "indices.bin", INDICES)
        verify(folder / "surface.bin", info["dataSHA256"])
        assert info["vertexSHA256"] == VERTICES and info["indexSHA256"] == INDICES
        assert info["format"] == 1 and info["vertexCount"] == hem.COUNT
        assert info["indexCount"] == hem.MODEL["indexCount"]
        self.data = data = (folder / "surface.bin").read_bytes()
        n = info["slotCount"]
        self.slots = slots = np.frombuffer(data, "<u2", hem.COUNT)
        self.mode = np.frombuffer(data, "<i2", 3*n, slots.nbytes).reshape(n, 3)
        assert np.array_equal(np.unique(slots), np.arange(n + 1))
        _, first, inverse = np.unique(hem.VERTICES["p"], axis=0, return_index=True, return_inverse=True)
        assert np.array_equal(slots, slots[first[inverse]]), "Split displacement across a seam"
        locked = [i for i, name in enumerate(hem.NAMES) if any(
            s in name for s in ("Hand", "Foot", "Toe", "Thumb", "Index", "Middle", "Ring", "Little"))]
        assert not slots[np.isin(hem.VERTICES["ids"][:, 0], locked)].any()
        # Only tags 1 and 2 select the two wrist arcs in the Metal shader.
        wrist = (hem.VERTICES["tag"] >> 8) & 255
        assert not slots[np.isin(wrist, [1, 2])].any()
        offset = slots.nbytes + self.mode.nbytes
        for i, (start, length) in enumerate(info["ranges"]):
            assert start == offset and length > 0
            assert self.mask(i).shape == (n,)
            offset += length
        assert offset == len(data)
        assert set(info["keys"].values()) == set(range(len(info["ranges"])))

    def mask(self, index):
        start, length = self.info["ranges"][index]
        stream = zlib.decompressobj()
        data = stream.decompress(self.data[start:start+length])
        assert stream.eof and not stream.unused_data
        return np.frombuffer(data, "<u2")

    def positions(self, key, coefficient):
        mask = self.mask(self.info["keys"][key])
        weight = (mask.astype(float) * coefficient * 1e-6 / 65535).astype("f4")
        delta = self.mode.astype("f4") * weight[:, None]
        return hem.VERTICES["p"] + np.pad(delta, ((1, 0), (0, 0)))[self.slots]

    def audit(self, work):
        catalog = read(work / "catalog.json")
        rows = read(HERE / "coverage.json")
        # A newly compressed slot map must still reconstruct the source
        # displacement exactly, including every duplicate material vertex.
        field = np.fromfile(work / "mode.i16", "<i2").reshape(hem.COUNT, 3)
        assert np.array_equal(np.pad(self.mode, ((1, 0), (0, 0)))[self.slots], field)
        self.recipes = {}
        assert len(rows) == len(catalog) == 760
        assert {r["source"] for r in rows} == set(catalog)
        covered = {}
        for row in rows:
            entry = catalog[row["source"]]
            assert row["products"] == entry["products"] and row["id"] == entry["id"]
            assert row["calibrated"] == entry["calibrated"]
            assert row["grids"] == {rate: c["frames"] for rate, c in entry["clips"].items()}
            assert row["minOrientationRatio"] >= .18 and row["clearanceBoundMM"] >= 12
            mask = self.mask(row["mask"])
            assert np.count_nonzero(mask) == row["activeSlots"] > 0
            peak = np.linalg.norm(self.mode * (mask[:, None].astype(float)/65535), axis=1).max()
            assert abs(peak * .0015 - row["peakMM"]) < .0001
            for clip in entry["clips"].values():
                assert self.info["keys"][clip["key"]] == row["mask"]
                assert self.recipes.setdefault(clip["key"], entry["id"]) == entry["id"]
                covered[clip["key"]] = row["mask"]
        assert self.info["keys"] == covered
        for name, expected in (("trainer", 727), ("studio", 716), ("example", 1)):
            entries = [r for r in rows if name in r["products"]]
            assert len(entries) == len({r["id"] for r in entries}) == expected
            samples = sum(r["grids"][min(r["grids"], key=int)] for r in entries)
            print(name, len(entries), "recipes,", samples, "native poses,", samples-len(entries), "midpoints")
        print(len(covered), "validated motion keys,", len(self.info["ranges"]), "compressed masks")


def middle(a, b):
    """Use shortest-arc rotation and rebuild world joints independently from the baker."""
    def blend(x, y):
        return ((np.asarray(x) + y) * .5).tolist()

    def turn(x, y):
        v = np.asarray(x) + np.copysign(1., np.dot(x, y)) * np.asarray(y)
        return (v / np.linalg.norm(v)).tolist()

    q = {j: turn(a["rotations"][j], b["rotations"][j]) for j in hem.NAMES}
    root = blend(a["root"], b["root"])
    world = Rotation.from_quat(list(q.values())).as_matrix()
    joints = np.empty_like(hem.REST)
    joints[0] = hem.REST[0] + root
    for i, joint in enumerate(hem.JOINTS[1:], 1):
        parent = joint["parent"]
        joints[i] = joints[parent] + world[parent] @ (hem.REST[i] - hem.REST[parent])
        world[i] = world[parent] @ world[i]
    props = {}
    for item, first in a["equipment"].items():
        last = b["equipment"][item]
        props[item] = dict(position=blend(first["position"], last["position"]),
                           rotation=turn(first["rotation"], last["rotation"]))
    return dict(time=(a["time"]+b["time"])/2, root=root, rotations=q, supports=b["supports"],
                positions=dict(zip(hem.NAMES, joints.tolist())), equipment=props)


def contact_check(surface, stage, clips, equipment):
    """Re-skin full floor bodies and torso/thigh pad contacts, including the wrist shader."""
    (stage / "clips").mkdir()
    shutil.copyfile(equipment, stage / "equipment.json")
    keys, poses = {}, 0
    for name in hem.BENCH + hem.FLOOR:
        clip = read(clips[name])
        assert clip["id"] == name
        keys[name] = clip["surfaceKey"]
        frames = clip["frames"]
        interleaved = [frames[0]]
        for a, b in zip(frames, frames[1:]):
            interleaved.extend([middle(a, b), b])
        poses += len(interleaved)
        clip["frames"] = interleaved
        (stage / "clips" / (name+".json")).write_text(json.dumps(clip, allow_nan=False))
    for label, factor in (("Narrow", -1.5), ("Standard", 0), ("Broad", 1.5)):
        print(label, len(keys), "support cases,", poses, "poses", flush=True)
        positions = {name: surface.positions(key, factor) for name, key in keys.items()}
        hem.check(stage, bind_positions=positions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="Directory from V5/catalog.py")
    parser.add_argument("--stage", type=Path, help="Check a built player with catalog.json and clips/<id>.json")
    parser.add_argument("--contacts", action="store_true", help="Run the full V4 support checks on each variant")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions for verification")
    hem.validate()
    surface = Surface(HERE / "Resources")
    surface.audit(args.work)
    if args.stage:
        root = args.stage
        entries = read(root / "catalog.json")
        clips = {e["id"]: root / "clips" / (e["id"] + ".json") for e in entries}
        assert len(clips) == len(entries)
        for name, path in clips.items():
            clip = read(path)
            assert clip["id"] == name and surface.recipes[clip["surfaceKey"]] == name, name
        hem.check_tracks(root)
    else:
        root = args.work
        clips = {}
        for entry in read(root / "catalog.json").values():
            if "trainer" in entry["products"]:
                native = entry["clips"][min(entry["clips"], key=int)]
                clips[entry["id"]] = root / "clips" / native["file"]
    if args.contacts:
        with tempfile.TemporaryDirectory() as folder:
            contact_check(surface, Path(folder), clips, root / "equipment.json")


if __name__ == "__main__":
    main()
