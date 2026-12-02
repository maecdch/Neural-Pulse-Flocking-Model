"""Download a small subject-separated subset with the original HaGRID boxes."""

import csv
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
from random import Random
import time
from urllib.error import URLError
from urllib.request import urlopen
import zipfile

from detect import DATA


SUBSET = "https://huggingface.co/datasets/ntsrigaud/hagrid-subset/resolve/a95c8e47b17dc2fc28f85294461114d8719bf0bb/"
ANNOTATIONS = (
    "https://rndml-team-cv.obs.ru-moscow-1.hc.sbercloud.ru/datasets/hagrid/"
    "hagrid_dataset_new_554800/annotations.zip"
)
CLASS_IDS = {"palm": 0, "fist": 1}
COUNTS = {"train": (80, 20), "val": (20, 10), "test": (25, 15)}


def download(url, destination):
    if destination.exists():
        return
    for attempt in range(3):
        try:
            with urlopen(url, timeout=45) as response:
                data = response.read()
            temporary = destination.with_suffix(destination.suffix + ".part")
            temporary.write_bytes(data)
            temporary.replace(destination)
            return
        except (URLError, OSError) as exc:
            if attempt == 2:
                raise RuntimeError(f"Could not download {url}") from exc
            time.sleep(2 ** attempt)


def label_lines(annotation):
    lines = []
    for name, (x, y, width, height) in zip(annotation["labels"], annotation["bboxes"]):
        if name in CLASS_IDS:
            lines.append(f"{CLASS_IDS[name]} {x + width / 2:.6f} {y + height / 2:.6f} "
                         f"{width:.6f} {height:.6f}")
    return lines


def transfer(item):
    split, source, lines = item
    name = Path(source).name
    image = DATA / "images" / split / name
    download(SUBSET + source, image)
    (DATA / "labels" / split / (image.stem + ".txt")).write_text(
        "\n".join(lines), encoding="utf-8",
    )


def main():
    DATA.mkdir(exist_ok=True)
    image_csv = DATA / "hagrid-annotations.csv"
    boxes_zip = DATA / "hagrid-boxes-v1.zip"
    download(SUBSET + "annotations.csv", image_csv)
    download(ANNOTATIONS, boxes_zip)

    with image_csv.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))

    rng = Random(42)
    samples = []
    subject_splits = {}
    with zipfile.ZipFile(boxes_zip) as archive:
        for split, (positives, negatives) in COUNTS.items():
            for folder in ("images", "labels"):
                (DATA / folder / split).mkdir(parents=True, exist_ok=True)
            for gesture, count in (("palm", positives), ("fist", positives), ("one", negatives)):
                with archive.open(f"{split}/{gesture}.json") as file:
                    annotations = json.load(io.TextIOWrapper(file, encoding="utf-8"))
                matches = []
                for row in rows:
                    if row["label"] != gesture:
                        continue
                    image_id = Path(row["image_path"]).stem
                    if image_id not in annotations:
                        continue
                    annotation = annotations[image_id]
                    lines = label_lines(annotation)
                    if bool(lines) == (gesture in CLASS_IDS):
                        matches.append((row["image_path"], annotation["user_id"], lines))

                # Use the original HaGRID subject split, even if the mirror differs.
                selected = rng.sample(sorted(matches), count)
                for source, subject, lines in selected:
                    previous = subject_splits.setdefault(subject, split)
                    if previous != split:
                        raise RuntimeError("The same subject appears in two splits.")
                    samples.append((split, source, lines))

    with ThreadPoolExecutor(max_workers=12) as pool:
        for index, _ in enumerate(pool.map(transfer, samples), start=1):
            if index % 25 == 0 or index == len(samples):
                print(f"Prepared {index}/{len(samples)} images", flush=True)

    print("Images by split:", dict(Counter(split for split, _, _ in samples)))


if __name__ == "__main__":
    main()
