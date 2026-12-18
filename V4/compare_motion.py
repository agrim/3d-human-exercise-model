"""Count nearly fixed local joint chains in two builds of the same catalog."""
import argparse
import json
import math
from pathlib import Path


JOINTS = ("spine", "chest", "leftClavicle", "rightClavicle", "neck", "head")


def excursion(clip):
    frames = clip["frames"]
    start = frames[0]["rotations"]
    # q and -q encode the same orientation. A small dot product means
    # a large excursion, irrespective of how many samples the clip has.
    cosine = min(abs(sum(x*y for x, y in zip(frame["rotations"][j], start[j])))
                 for frame in frames for j in JOINTS)
    return 2*math.degrees(math.acos(min(1., cosine)))


def measure(stage):
    results = {}
    for entry in json.loads((stage / "catalog.json").read_text()):
        name = entry["id"]
        if name == "squat-and-curl":  # authoring example outside the app catalog
            continue
        clip = json.loads((stage / "clips" / (name + ".json")).read_text())
        if clip["repeat"]["mode"] != "hold":
            results[name] = excursion(clip)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("revised", type=Path)
    args = parser.parse_args()
    before, after = measure(args.previous), measure(args.revised)
    if not before or before.keys() != after.keys():
        parser.error("Expected matching nonempty movement catalogs")
    print("Moving exercises", len(after))
    for title, results in (("Previous", before), ("Revised", after)):
        print(title, sum(a < .5 for a in results.values()), "below 0.5 degrees")
    print("Still below threshold", sorted(k for k, a in after.items() if a < .5))
    print("Newly below threshold", sorted(k for k, a in after.items() if a < .5 <= before[k]))
