"""Audit the exported V4 mesh and posed support surfaces against a built EML clip directory."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parent / "Resources"
MODEL = json.loads((ROOT / "model.json").read_text())
JOINTS = MODEL["joints"]
NAMES = [j["name"] for j in JOINTS]
REST = np.array([j["position"] for j in JOINTS])
COUNT = MODEL["vertexCount"]
VERTICES = np.fromfile(ROOT / "vertices.bin", np.dtype([
    ("p", "<f4", 3), ("n", "<f4", 3), ("ids", "u1", 4),
    ("weights", "u1", 4), ("group", "<u4"), ("tag", "<u4")]), count=COUNT)
DATA = np.fromfile(ROOT / "vertices.bin", np.int8, offset=COUNT*40).reshape(COUNT, 4, 12)
KEYS = DATA[:, :, :8].view("<i2")
BENCH = ["arnold-press", "dumbbell-shoulder-press", "overhead-dumbbell-triceps-extension",
         "incline-bench-press", "incline-dumbbell-press", "incline-dumbbell-curl",
         "decline-bench-press", "chest-supported-dumbbell-row", "leg-press"]
FLOOR = ["overhead-press", "bodyweight-squat", "push-up", "plank", "knee-push-up", "ab-wheel-rollout"]


def validate():
    indices = np.fromfile(ROOT / "indices.bin", "<u4")
    assert len(indices) == MODEL["indexCount"] and indices.max() < COUNT
    assert np.all(VERTICES["weights"].sum(1) == 255)
    assert set(KEYS[:, :, 3].ravel()) == set(range(12))
    assert np.isfinite(VERTICES["p"]).all() and np.isfinite(VERTICES["n"]).all()
    # A contour can be represented in several material batches.
    _, first, inverse = np.unique(VERTICES["p"], axis=0, return_index=True, return_inverse=True)
    assert np.array_equal(KEYS, KEYS[first[inverse]])
    assert not KEYS[VERTICES["p"][:, 1] < .14, :, :3].any()
    # Thin muscle boundaries must retain their winding through each shape.
    def area(p):
        a, b, c = p[indices.reshape(-1, 3)].transpose(1, 0, 2)
        return np.cross(b-a, c-a)
    rest = area(VERTICES["p"])
    for w in list(np.eye(12)[1:]) + [np.ones(12)]:
        p = VERTICES["p"] + np.einsum("ij,ijk->ik", w[KEYS[:, :, 3]], KEYS[:, :, :3])*1e-6
        assert np.all((area(p)*rest).sum(1) > 0), w
    print(COUNT, "vertices,", len(indices)//3, "triangles, eleven shape channels")


def weights(frame, duration):
    pos = frame["positions"]
    def axis(a, b):
        v = np.subtract(pos[b], pos[a])
        return v / np.linalg.norm(v)
    torso = axis("pelvis", "neck")
    cycles = max(1, int(duration/4+.5))*frame["time"]/duration
    t = (cycles - np.array([.065, .015])) % 1
    u = np.where(t < .56, 1 - t/.56, np.maximum(0, (t-.60)/.40))
    out = [0, *(min(1, duration/3)*u*u*(3-2*u))]
    for side in ("left", "right"):
        arm = axis(side+"UpperArm", side+"Forearm")
        leg = axis(side+"Thigh", side+"Shin")
        out.extend([.5-.5*arm@axis(side+"Forearm", side+"Hand"),
                    .5-.5*leg@axis(side+"Shin", side+"Foot"),
                    .5+.5*arm@torso, .5+.5*leg@torso])
    if "simulation" in frame:
        out = [0, *frame["simulation"]]
    forward = np.cross(axis("rightUpperArm", "leftUpperArm"), torso)
    supported = any(s["body"] == "chest" for s in frame.get("supports", []))
    pressure = np.clip((-forward[1]-.2)/.5, 0, 1) if supported else 0
    out.append(out[1]*pressure)
    out[1] *= 1-pressure
    out[2] *= 1-.65*pressure
    return np.array(out)


def skin(frame, duration, select, bind=None):
    vertices, keys = VERTICES[select], KEYS[select]
    w = weights(frame, duration)[keys[:, :, 3]]
    rest = vertices["p"] if bind is None else bind[select]
    p = rest + np.einsum("ij,ijk->ik", w, keys[:, :, :3])*.000001
    rotations = Rotation.from_quat([frame["rotations"][j] for j in NAMES]).as_matrix()
    for k, joint in enumerate(JOINTS):
        if joint["parent"] >= 0:
            rotations[k] = rotations[joint["parent"]] @ rotations[k]
    pos = np.array([frame["positions"][j] for j in NAMES])
    body = np.zeros_like(p)
    for k in range(4):
        ids = vertices["ids"][:, k]
        local = np.einsum("ijk,ik->ij", rotations[ids], p-REST[ids])
        body += (local + pos[ids]) * (vertices["weights"][:, k, None]/255.)
    # The wrist shader adds the difference between quaternion and linear blends.
    tag = vertices["tag"]
    for code, name in enumerate(MODEL["wristPivots"], 1):
        mask = (tag >> 8 & 255) == code
        if not mask.any():
            continue
        k = NAMES.index(name)
        a, b = (tag[mask] >> 16) & 255, tag[mask] >> 24
        t = (b/(a+b))[:, None]
        q = np.array(frame["rotations"][name])
        if q[3] < 0:
            q = -q
        offsets = p[mask] - REST[k]
        chord = offsets + t*(Rotation.from_quat(q).apply(offsets)-offsets)
        arc = Rotation.from_quat(q*t + (1-t)*[0, 0, 0, 1]).apply(offsets)
        body[mask] += ((arc-chord) @ rotations[JOINTS[k]["parent"]].T) * ((a+b)/255)[:, None]
    return body


def check_tracks(stage):
    sizes, breaths, plants = [], [], []
    feet = np.isin(VERTICES["ids"][:, 0], [NAMES.index(side+joint)
                   for side in ("left", "right") for joint in ("Foot", "Toe")])
    for entry in json.loads((stage/"catalog.json").read_text()):
        name = entry["id"]
        clip = json.loads((stage/"clips"/(name+".json")).read_text())
        track = np.asarray(clip["dynamics"])
        assert track.shape[1:] == (10,) and 2 <= len(track) <= 3601, name
        assert np.all((0 <= track) & (track <= 1)), name
        if clip["repeat"]["mode"] != "once":
            assert np.array_equal(track[0], track[-1]), name
        # The toe tips extend past the EML ball landmark. Check the actual
        # deformed mesh throughout the gait, including heel rise and toe-off.
        phases = {frame["phase"] for frame in clip["frames"]}
        if "stride-1" in phases or {"load", "take-off", "stand"} <= phases:
            grounded = []
            for frame in clip["frames"]:
                level = .22 if name == "mk-box-jump" and frame["time"] > .61*clip["duration"] else 0.
                low = skin(frame, clip["duration"], feet)[:, 1].min() - level
                assert low > -.004, (name, frame["time"], low)
                sole = min(point[1] for key, point in frame["landmarks"].items()
                           if key.endswith(("Heel", "Ball")))
                if sole - level < .004:
                    assert abs(low) < .005, (name, frame["time"], low)
                    grounded.append(low)
            assert grounded, name
            plants.extend(grounded)
        breaths.append((float(np.ptp(track[:, 0])), name))
        sizes.append(len(json.dumps(clip["dynamics"], separators=(",", ":"))))
    if plants:
        print(len(plants), "planted samples, sole range in mm", np.round([min(plants)*1000, max(plants)*1000], 2))
    assert min(breaths)[0] > 0, min(breaths)
    print(len(sizes), "tracks, median bytes", np.median(sizes), "smallest rib excursion", min(breaths))


def check(stage, *, bind_positions=None):
    kit = json.loads((stage/"equipment.json").read_text())
    owner = VERTICES["ids"][:, 0]
    torso = [NAMES.index(k) for k in ("pelvis", "spine", "chest", "neck", "head")]
    failures = []
    for name in BENCH + FLOOR:
        clip = json.loads((stage/"clips"/(name+".json")).read_text())
        bind = bind_positions[name] if bind_positions is not None else None
        limits, depth = [], 0
        if name in BENCH:
            apparatus = clip["equipment"][0]
            parts = kit[apparatus["kind"]]["visual"]
            select = np.isin(owner, torso + [NAMES.index(k+"Thigh") for k in ("left", "right")])
            back = {"leg-press": 8, "chest-supported-dumbbell-row": 0}.get(name, 1)
        for frame in clip["frames"]:
            if "dynamics" in clip:
                track = np.asarray(clip["dynamics"])
                x = frame["time"]/clip["duration"]*(len(track)-1)
                i = min(int(x), len(track)-2)
                frame["simulation"] = track[i]+(track[i+1]-track[i])*(x-i)
            if name in FLOOR:
                limits.append(skin(frame, clip["duration"], slice(None), bind)[:, 1].min())
                continue
            body = skin(frame, clip["duration"], select, bind)
            item = frame["equipment"][apparatus["id"]]
            local = Rotation.from_quat(item["rotation"]).inv().apply(body-item["position"])
            for index, part in enumerate(parts):
                if part["shape"] != "box":
                    continue
                half = np.array(part["dimensions"])/2
                plane = Rotation.from_euler("xyz", part["rotation"], degrees=True)
                points = plane.inv().apply(local-part["position"])
                depth = max(depth, np.min(half-abs(points), axis=1).max())
                if index == back:
                    contact = np.isin(owner[select], torso) & (abs(points[:, 0]) <= half[0]) & (abs(points[:, 2]) <= half[2])
                    limits.append(points[contact, 1].min()-half[1])
        print(name, "min/max gap and penetration (mm)", np.round(np.array([min(limits), max(limits), depth])*1000, 2), flush=True)
        if depth >= .004 or max(abs(np.array(limits))) > .005:
            failures.append(name)
    assert not failures, failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path)
    args = parser.parse_args()
    validate()
    if args.stage:
        check_tracks(args.stage)
        check(args.stage)
