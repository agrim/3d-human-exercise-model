"""Project the licensed GNM v4.0 Body preview's body_000 onto the V4 bind surface."""

import argparse
import hashlib
from pathlib import Path
import sys

import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "V4"))
import check_surface as hem

GNM = "262c7a3ff1a3b28926b3b251324a58c465eace7a8d1950c9da28f41db3556353"
VERTICES = "9a54af553c6468f7484d9dac0af9a79d806953a5b594c28b21ce299318d30a9f"
INDICES = "ee022d21cb401d4ec1ad49d24a86e1832115d26551eaa1f844362234f922f86a"
REST = dict(zip(hem.NAMES, hem.REST))
SIDES = ("left", "right")
SEGMENTS = (
    ("UpperArm", "Forearm", "arm", "elbow"),
    ("Forearm", "Hand", "elbow", "hand"),
    ("Thigh", "Shin", "leg", "knee"),
    ("Shin", "Foot", "knee", "foot"),
    ("Foot", "Toe", "foot", "toe_base"),
)


def verify(path, expected):
    with path.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected source for this transfer: {path}")


def unit(vector):
    return vector / np.linalg.norm(vector)


def align(a, b):
    a, b = unit(a), unit(b)
    cross = np.cross(a, b)
    if np.linalg.norm(cross) < 1e-8:
        if a @ b < 0:
            raise ValueError("Ambiguous half-turn in the donor rig")
        return np.eye(3)
    return Rotation.from_rotvec(unit(cross) * np.arccos(np.clip(a @ b, -1, 1))).as_matrix()


def fitted_skin(z):
    """Use GNM skeletal controls only to register the donor field, never as runtime bones."""
    names = list(z["joint_names"])
    controls = list(z["identity_names"])
    joints = z["template_joint_positions"].astype(float)
    basis = z["joint_identity_basis"].astype(float)
    scale = np.zeros(len(controls))
    pairs = []
    for side in SIDES:
        for first, last, parent, child in SEGMENTS:
            i, j = (names.index(side + "_" + k) for k in (parent, child))
            length = np.linalg.norm(REST[side + first] - REST[side + last])
            scale[controls.index(f"skel_{side}_{child}")] = length / np.linalg.norm(joints[i] - joints[j]) - 1
            pairs.append((i, j, length))
    joints += np.tensordot(scale, basis, axes=1)
    mode = controls.index("body_000")
    if (any(abs(np.linalg.norm(joints[i] - joints[j]) - length) > 1e-7 for i, j, length in pairs)
            or np.any(basis[mode, [i for i, n in enumerate(names) if not n.endswith("_eye")]])):
        raise ValueError("Incompatible skeletal or residual basis")

    # Register the control joints. The Body helpers are procedural. Only the
    # neutral template and identity displacement are transferred here.
    rest = dict(zip(names, joints))
    transforms = {}
    for side in SIDES:
        prefix = side + "_"
        for first, last, parent, child in SEGMENTS[:-1]:
            turn = align(rest[prefix + child] - rest[prefix + parent],
                         REST[side + last] - REST[side + first])
            transforms[prefix + parent] = turn, REST[side + first]
        ankle = rest[prefix + "foot"]
        toe = rest[prefix + "toe_base"] - ankle
        target = REST[side + "Toe"] - REST[side + "Foot"]
        yaw = align(toe * [1, 0, 1], target * [1, 0, 1])
        transforms[prefix + "foot"] = yaw, REST[side + "Foot"]
        transforms[prefix + "toe_base"] = yaw, REST[side + "Foot"] + yaw @ toe
        transforms[prefix + "shoulder"] = (np.eye(3), REST[side + "UpperArm"]
                                           - (rest[prefix + "arm"] - rest[prefix + "shoulder"]))
        palm, hand = REST[side + "Hand"], rest[prefix + "hand"]
        rays = [unit(REST[side + k + "1"] - palm) for k in ("Index", "Middle", "Ring", "Little")]
        donor = [unit(rest[prefix + "hand_" + k + "_1"] - hand) for k in ("index", "middle", "ring", "pinky")]
        turn = Rotation.align_vectors(rays, donor)[0].as_matrix()
        for name in names:
            if name.startswith(prefix + "hand"):
                transforms[name] = turn, palm + turn @ (rest[name] - hand)
    pelvis = (rest["left_leg"] + rest["right_leg"]) * .5
    upper = (rest["left_arm"] + rest["right_arm"]) * .5
    low = (REST["leftThigh"] + REST["rightThigh"]) * .5 - pelvis
    high = (REST["leftUpperArm"] + REST["rightUpperArm"]) * .5 - upper
    for name in ("hips", "spine_1", "spine_2", "spine_3", "neck", "head", "left_eye", "right_eye"):
        t = np.clip((rest[name][1] - pelvis[1]) / (upper[1] - pelvis[1]), 0, 1)
        transforms[name] = np.eye(3), rest[name] + (1 - t) * low + t * high
    if set(transforms) != set(names) or len(names) != 64:
        raise ValueError("Unmapped GNM controls")

    shapes = z["vertex_identity_basis"]
    vertices = z["template_vertex_positions"].astype(float) + np.tensordot(scale, shapes, axes=1)
    offsets = shapes[mode].astype(float)
    weights = z["skinning_weights"].astype(float)
    position, displacement = np.zeros_like(vertices), np.zeros_like(vertices)
    for i, name in enumerate(names):
        turn, origin = transforms[name]
        select = weights[i] > 0
        w = weights[i, select, None]
        position[select] += w * ((vertices[select] - joints[i]) @ turn.T + origin)
        displacement[select] += w * (offsets[select] @ turn.T)
    groups = dict(zip(z["vertex_group_names"], z["vertex_groups"] > .5))
    keep = groups["skin"] & ~(groups["head"] | groups["left_hand"] | groups["right_hand"])
    return position[keep], displacement[keep]


def step(lo, hi, x):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def project(points, offsets):
    """Smooth spatially, so every material copy of a bind vertex moves identically."""
    target = hem.VERTICES["p"].astype(float)
    mirror = np.array([-1., 1., 1.])
    samples = np.concatenate((points, points * mirror))
    vectors = np.concatenate((offsets, offsets * mirror))
    spacing, start = .009, np.array([-.405, -.144, -.252])
    cells = tuple(np.rint((samples - start) / spacing).astype(int).T)
    locations = (target - start).T / spacing

    def smooth(values):
        grid = np.zeros((91, 230, 61))
        np.add.at(grid, cells, values)
        blurred = gaussian_filter(grid, sigma=.030 / spacing, mode="constant", truncate=4.5)
        return map_coordinates(blurred, locations, order=1, mode="nearest")

    field = np.column_stack([smooth(component) for component in vectors.T]) / (smooth(1.)[:, None] + .0005)
    # Fade at the extremities, inner thighs and folds between arms and chest.
    x, y = np.abs(target[:, 0]), target[:, 1]
    arm = step(.135, .19, x) * (1 - step(1.14, 1.36, y))
    gain = step(.16, .315, y) * (1 - step(1.34, 1.48, y)) * (1 - arm * (1 - step(.965, 1.10, y)))
    gain *= 1 - (1 - step(.021, .075, x)) * (1 - step(.832, .959, y))
    gain *= 1 - step(.109, .149, x) * step(1.140, 1.218, y) * (1 - step(1.37, 1.45, y))
    packed = np.rint(field * gain[:, None] * 1e6)
    protected = [i for i, n in enumerate(hem.NAMES) if any(
        k in n for k in ("Hand", "Toe", "Foot", "Thumb", "Index", "Middle", "Little", "Ring"))]
    if (not np.isfinite(packed).all() or np.max(abs(packed)) > 32767
            or packed[np.isin(hem.VERTICES["ids"][:, 0], protected)].any()
            or packed[np.isin(hem.VERTICES["tag"] >> 8 & 255, [1, 2])].any()):
        raise ValueError("Unsafe transfer or displacement overflow")
    return packed.astype("<i2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Verified google/gnm-v4/v4_0/gnm_body.npz")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    verify(args.archive, GNM)
    verify(hem.ROOT / "vertices.bin", VERTICES)
    verify(hem.ROOT / "indices.bin", INDICES)
    with np.load(args.archive, allow_pickle=False) as body:
        delta = project(*fitted_skin(body))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    delta.tofile(args.out)
    print(len(delta), "vertices,", np.count_nonzero(delta.any(axis=1)), "active,",
          hashlib.sha256(delta.tobytes()).hexdigest())


if __name__ == "__main__":
    main()
