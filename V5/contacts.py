"""Offline envelope of a detailed V4 clip, including the poses between samples."""

import ctypes
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy.spatial.transform import Rotation

from transfer import hem, step


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def compile_kernel(destination):
    subprocess.run(["c++", "-std=c++17", "-O3", "-fPIC", "-shared",
                    str(Path(__file__).with_name("sweep.cpp")), "-o", str(destination)], check=True)


def interleave(values, *, rotations=False):
    a = np.asarray(values, dtype=float)
    v = np.empty((2 * len(a) - 1, *a.shape[1:]))
    v[::2] = a
    if rotations:
        # Halfway along the short arc is the normalized sum.
        sign = np.where((a[:-1] * a[1:]).sum(-1, keepdims=True) < 0, -1, 1)
        v[1::2] = a[:-1] + sign * a[1:]
        v /= np.linalg.norm(v, axis=-1, keepdims=True)
    else:
        v[1::2] = .5 * (a[:-1] + a[1:])
    return v


def transforms(clip):
    frames = clip["frames"]
    if clip["joints"] != hem.NAMES or len(hem.NAMES) != 51:
        raise ValueError("Unexpected V4 skeleton")
    q = interleave([[f["rotations"][j] for j in hem.NAMES] for f in frames], rotations=True)
    world = Rotation.from_quat(q.reshape(-1, 4)).as_matrix().reshape(len(q), 51, 3, 3)
    positions = np.empty((len(q), 51, 3))
    positions[:, 0] = interleave([f["root"] for f in frames]) + hem.REST[0]
    for j, joint in enumerate(hem.JOINTS[1:], 1):
        parent = joint["parent"]
        positions[:, j] = positions[:, parent] + world[:, parent] @ (hem.REST[j] - hem.REST[parent])
        world[:, j] = world[:, parent] @ world[:, j]
    solved = np.array([[f["positions"][j] for j in hem.NAMES] for f in frames])
    if np.max(np.abs(solved - positions[::2])) > 1e-6:
        raise ValueError(f"{clip['id']}: FK disagrees with compiler")
    skin = np.empty((len(q), 51, 4, 3))
    skin[:, :, :3] = world
    skin[:, :, 3] = positions - np.einsum("fjik,jk->fji", world, hem.REST)
    t = interleave([f["time"] for f in frames]) / clip["duration"]
    track = np.asarray(clip["dynamics"])
    if track.shape[1:] != (10,) or not np.all((track >= 0) & (track <= 1)):
        raise ValueError("Invalid dynamics")
    x = np.clip(t, 0, 1) * (len(track) - 1)
    i = np.minimum(x.astype(int), len(track) - 2)
    motion = np.zeros((len(q), 12))
    motion[:, 1:11] = track[i] + (track[i+1] - track[i]) * (x-i)[:, None]

    def axis(a, b):
        v = positions[:, hem.NAMES.index(b)] - positions[:, hem.NAMES.index(a)]
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    supported = [any(s["body"] == "chest" for s in f["supports"]) for f in frames]
    front = np.cross(axis("rightUpperArm", "leftUpperArm"), axis("pelvis", "neck"))
    pressure = np.clip((-front[:, 1] - .2) / .5, 0, 1) * np.repeat(supported, 2)[1:]
    motion[:, 11] = motion[:, 1] * pressure
    motion[:, 1] *= 1 - pressure
    motion[:, 2] *= 1 - .65 * pressure
    return skin, motion


def bounds(part):
    """Local boxes enclosing the components drawn by both Metal and WebGL."""
    x, y, z = part["dimensions"]
    r, w = max(y, z) / 2, x / 2
    shape = part["shape"]
    if shape in ("box", "ball"):
        yield [0, 0, 0], [w, y/2, z/2]
    elif shape == "rod":
        yield [0, 0, 0], [w, r, r]
    elif shape in ("barbell", "dumbbell"):
        single = shape == "dumbbell"
        thickness = x * .24 if single else min(.12, x * .09)
        tip = w - (.004 if single else .055)
        radius = .0145 if single else .024
        yield [0, 0, 0], [w, radius, radius]
        for sign in (-1, 1):
            yield [sign * (tip - thickness/2 - .0045), 0, 0], [thickness/2 + .0075, r*1.003, r*1.003]
    elif shape == "kettlebell":
        center = -(1.55 * r + .02)
        yield [0, center, 0], [r, r, r]
        yield [0, center/2, 0], [max(w, r*.55) + .017, -center/2 + .017, .017]
    else:
        raise ValueError(f"Review new solid {shape}")


def equipment(clip, kit):
    frames = clip["frames"]
    boxes = []
    n = len(frames) * 2 - 1
    for item in clip["equipment"]:
        poses = [f["equipment"][item["id"]] for f in frames]
        pos = interleave([p["position"] for p in poses])
        rot = Rotation.from_quat(interleave([p["rotation"] for p in poses], rotations=True)).as_matrix()
        for part in kit[item["kind"]]["visual"]:
            turn = rot @ Rotation.from_euler("xyz", part["rotation"], degrees=True).as_matrix()
            at = pos + rot @ part["position"]
            for delta, half in bounds(part):
                box = np.empty((n, 5, 3))
                box[:, :3] = turn.transpose(0, 2, 1)
                box[:, 3] = at + turn @ delta
                box[:, 4] = half
                boxes.append(box)
    for line in clip["connections"]:
        def end(label):
            endpoint = line[label]
            return interleave([f["equipment"][endpoint["item"]]["sockets"][endpoint["socket"]]
                               for f in frames])
        a, b = end("from"), end("to")
        length = np.linalg.norm(b - a, axis=-1)
        axis = (b - a) / np.maximum(length, 1e-12)[:, None]
        axis[length < 1e-12] = [1, 0, 0]
        other = np.cross(axis, [0, 1, 0])
        near_vertical = np.abs(axis[:, 1]) > .9
        other[near_vertical] = np.cross(axis[near_vertical], [1, 0, 0])
        other /= np.linalg.norm(other, axis=-1, keepdims=True)
        box = np.empty((n, 5, 3))
        box[:, 0], box[:, 1], box[:, 2] = axis, other, np.cross(axis, other)
        box[:, 3] = .5 * (a + b)
        box[:, 4] = .012 if line["kind"] == "rope" else .006
        box[:, 4, 0] = np.maximum(.5e-6, length/2)
        boxes.append(box)
    return np.stack(boxes, axis=1) if boxes else np.empty((n, 0, 5, 3))


class Envelope:
    def __init__(self, work, kernel):
        self.work = work
        self.kit = read(work / "equipment.json")
        self.lib = ctypes.CDLL(str(kernel.resolve()))
        integer = ctypes.c_int
        real = np.ctypeslib.ndpointer(dtype=np.float64, flags="C_CONTIGUOUS")
        index = np.ctypeslib.ndpointer(dtype=np.uint32, flags="C_CONTIGUOUS")
        self.lib.sweep.argtypes = [integer] * 3 + [real] * 5
        self.lib.sweep.restype = integer
        self.lib.winding.argtypes = [integer, integer, real, index, real]
        self.lib.winding.restype = ctypes.c_double
        self.indices = np.fromfile(hem.ROOT / "indices.bin", "<u4").reshape(-1, 3)
        v = hem.VERTICES
        if (self.indices.max() >= hem.COUNT or v["ids"].max() >= 51
                or hem.KEYS[:, :, 3].min() < 0 or hem.KEYS[:, :, 3].max() > 11
                or not np.all(v["weights"].sum(1) == 255)):
            raise ValueError("Invalid mesh layout")
        keys = hem.KEYS.astype(float)
        keys[:, :, :3] *= 1e-6
        self.vertices = np.column_stack([v["p"], v["ids"], v["weights"] / 255., keys.reshape(-1, 16)])
        self.mode = np.fromfile(work / "mode.i16", "<i2").reshape(hem.COUNT, 3)
        self.active = np.flatnonzero(self.mode.any(axis=1))
        self.segment = self.vertices[self.active]
        _, first, self.inverse = np.unique(v["p"][self.active], axis=0, return_index=True, return_inverse=True)
        # Keep slots in mesh order for spatially coherent compression.
        order = np.argsort(first)
        self.first = first[order]
        self.inverse = np.argsort(order)[self.inverse]
        if not np.array_equal(self.mode[self.active], self.mode[self.active[self.first[self.inverse]]]):
            raise ValueError("Displacement seam")
        self.length = np.linalg.norm(self.mode[self.active[self.first]], axis=1) * 1e-6

    def measure(self, entry):
        minima = np.full(len(self.active), np.inf)
        for info in entry["clips"].values():
            clip = read(self.work / "clips" / info["file"])
            if (clip["surfaceKey"] != info["key"] or len(clip["frames"]) != info["frames"]
                    or entry["id"] != clip["id"]):
                raise ValueError("Stale clip")
            skin, motion = transforms(clip)
            solids = equipment(clip, self.kit)
            if not np.isfinite(solids).all() or self.lib.sweep(
                    len(self.active), len(skin), solids.shape[1],
                    self.segment, skin, motion, solids, minima):
                raise ValueError(f"Non-finite geometry in {entry['id']}")
        # Material boundaries use duplicate vertices. The smallest clearance
        # across every copy, sample, midpoint and grid protects the entire seam.
        margin = np.full(len(self.first), np.inf)
        np.minimum.at(margin, self.inverse, minima)
        if not np.isfinite(margin).all():
            raise ValueError("Incomplete sweep")
        return margin

    def mask(self, margin, fade_end=.128):
        # Leave a 12 mm band fixed. With nonnegative normalized bone weights,
        # skinning cannot increase a displacement's length. Subtracting that
        # length from the minimum observed separation bounds both variants.
        mask = np.rint(step(.012, fade_end, margin) * 65535).astype("<u2")
        change = self.length * 1.5 * (mask / 65535.)
        if not np.all((mask == 0) | (margin - change >= .012)):
            raise ValueError("Displacement enters a contact band")
        return mask

    def orientation(self, mask):
        delta = np.zeros((hem.COUNT, 3))
        delta[self.active] = self.mode[self.active] * 1e-6 * (mask[self.inverse, None] / 65535.)
        return self.lib.winding(hem.COUNT, len(self.indices), self.vertices, self.indices, delta)
