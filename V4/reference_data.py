"""Reference metadata for the local review pages. No network or solver imports."""

import json
import re
from pathlib import Path

HERE = Path(__file__).parent


def recordings():
    records = json.loads((HERE / "references.json").read_text())
    previous = json.loads((HERE / "video_comparison.json").read_text())["videos"]
    for i, row in previous.items():
        records["w" + i] = {
            k: row[k] for k in ("recipe", "video", "author", "angle", "sha256")
        }
        records["w" + i].update(source=row["video"], license="CC BY-SA 4.0")
    return records


def review_data(*, include_loops=True, include_capture=True):
    scores = json.loads((HERE / "camera_scores.json").read_text())
    records = recordings()
    fits = {k: v["reference"] for k, v in scores["fits"].items()}
    for k, row in json.loads((HERE / "timing.json").read_text()).items():
        fits[k] = "w" + row["videoId"]
    if records.keys() != scores["videos"].keys():
        raise ValueError("Reference inventory differs from the scored clips")
    for i, row in records.items():
        if not row["video"].startswith(
            (
                "https://wger.de/media/exercise-video/",
                "https://d34w7g4gy10iej.cloudfront.net/video/",
            )
        ):
            raise ValueError("Unexpected review source")
        row.update(scores["videos"][i])
        row["provider"] = "DVIDS" if i.startswith("d") else "wger"
        row["fitted"] = fits.get(row["recipe"]) == i
    if include_loops:
        # These views were measured again after fitting an independent filmed loop.
        for row in loop_data().values():
            for i, measurement in row.get("otherViews", {}).items():
                if records[i]["recipe"] != row["recipe"]:
                    raise ValueError(f"Different exercise for {i}")
                records[i].update(measurement)
    if include_loops and include_capture:
        for k, row in capture_data().items():
            for i, measurement in row.get("otherViews", {}).items():
                if records[i]["recipe"] != k:
                    raise ValueError(f"Different exercise for {i}")
                records[i].update(measurement)
    return records, fits


def capture_data():
    return json.loads((HERE / "capture_scores.json").read_text())


def loop_data():
    sources = json.loads((HERE / "loops.json").read_text())
    results = json.loads((HERE / "loop_scores.json").read_text())
    if sources.keys() != results.keys():
        raise ValueError("Loop inventory differs from the measured clips")
    for i, row in sources.items():
        if row["recipe"] != results[i]["recipe"] or not row["source"].startswith(
            "https://www.strengthlog.com/"
        ):
            raise ValueError(f"Check loop source {i}")
        row.update(results[i])
    return sources


def watch_data():
    """Candidate links alone are never evidence of measurement."""
    data = json.loads((HERE / "watch.json").read_text())
    for row in data.values():
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", row["id"]):
            raise ValueError("Invalid YouTube video ID")
        row["source"] = "https://www.youtube.com/watch?v=" + row["id"]
        row["provider"] = "YouTube"
    return data


def tracked_videos():
    """Show measured videos first and retain rejected alternatives with a reason."""
    by_key = {}
    for i, r in json.loads((HERE / "captures.json").read_text()).items():
        if r["provider"] != "YouTube":
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", i):
            raise ValueError(i)
        reps = r.get("reps", [])
        second = int(r.get("playerStart", 0) + (reps[0]["start"] if reps else 0))
        by_key.setdefault(r["recipe"], []).append(
            {
                "source": f"https://www.youtube.com/watch?v={i}&t={second}s",
                "title": r["title"],
                "author": r["author"],
                "videoId": i,
                "cycles": len(reps),
                "variant": bool(r.get("exclude")),
                "note": r.get("exclude")
                or r.get("reason")
                or f"{r['angle']} · {len(reps)} measured",
            }
        )
    for rows in by_key.values():
        rows.sort(key=lambda row: (row["variant"], -row["cycles"]))
    return by_key
