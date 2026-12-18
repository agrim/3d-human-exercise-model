"""Reference metadata for the local review pages. No network or solver imports."""

import json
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


def review_data():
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
    return records, fits
