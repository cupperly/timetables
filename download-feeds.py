#!/usr/bin/env python3

import time
import zipfile
from pathlib import Path

import httpx
import yaml


MANIFEST = Path("feeds.yaml")
DATA_DIR = Path("data")
LOG_FILE = Path("log.txt")

RETRIES = 3
DELAY_SECONDS = 0.2

REQUIRED_GTFS_FILES = {
    "agency.txt",
    "stops.txt",
    "routes.txt",
    "trips.txt",
    "stop_times.txt",
}


def validate_gtfs(path: Path) -> None:
    if not zipfile.is_zipfile(path):
        raise ValueError("Not a valid ZIP")

    with zipfile.ZipFile(path) as archive:
        files = {Path(name).name for name in archive.namelist()}

    missing = REQUIRED_GTFS_FILES - files
    if missing:
        raise ValueError(f"Missing GTFS files: {', '.join(sorted(missing))}")


def download(client: httpx.Client, url: str, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")

    for attempt in range(1, RETRIES + 1):
        tmp.unlink(missing_ok=True)

        try:
            with client.stream("GET", url) as response:
                response.raise_for_status()

                with tmp.open("wb") as f:
                    for chunk in response.iter_bytes():
                        f.write(chunk)

            validate_gtfs(tmp)
            tmp.replace(dest)
            return

        except Exception:
            tmp.unlink(missing_ok=True)

            if attempt == RETRIES:
                raise

            time.sleep(attempt * 2)


def main() -> None:
    with MANIFEST.open(encoding="utf-8") as f:
        feeds = yaml.safe_load(f)["feeds"]

    DATA_DIR.mkdir(exist_ok=True)

    failures = []
    successes = 0
    skipped = 0

    timeout = httpx.Timeout(connect=15, read=60, write=60, pool=15)

    with httpx.Client(
        follow_redirects=True,
        timeout=timeout,
        headers={"User-Agent": "Mozilla/5.0"},
    ) as client:
        for feed in feeds:
            feed_id = feed["id"]
            name = feed["name"]
            url = feed["url"]

            dest = DATA_DIR / f"{feed_id}.gtfs.zip"

            print(f"{name} ({feed_id})")

            if dest.exists():
                try:
                    validate_gtfs(dest)
                    print("  ↷ already downloaded")
                    skipped += 1
                    continue
                except Exception:
                    pass

            try:
                download(client, url, dest)
                print(f"  ✓ {dest}")
                successes += 1

            except Exception as error:
                print(f"  ✗ {error}")

                failures.append(
                    f"ID: {feed_id}\n"
                    f"Name: {name}\n"
                    f"URL: {url}\n"
                    f"Error: {type(error).__name__}: {error}\n"
                )

            time.sleep(DELAY_SECONDS)

    with LOG_FILE.open("w", encoding="utf-8") as f:
        f.write(f"Downloaded: {successes}\n")
        f.write(f"Skipped: {skipped}\n")
        f.write(f"Failed: {len(failures)}\n\n")

        if failures:
            f.write("FAILED DOWNLOADS\n")
            f.write("=" * 60 + "\n\n")
            f.write("\n".join(failures))
        else:
            f.write("No failures.\n")

    print(
        f"\nDone: {successes} downloaded, "
        f"{skipped} skipped, "
        f"{len(failures)} failed."
    )


if __name__ == "__main__":
    main()