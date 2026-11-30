"""List, range-probe, or import the official hackathon GeoTIFFs."""

import argparse
import json
import re
import sys
from contextlib import ExitStack
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API = "https://cloud-api.yandex.net/v1/disk/public/resources"
SHARE = "https://disk.360.yandex.ru/d/Zhyc4ejuktGGog"
TIMEOUT = 45
PROBE_BYTES = 16 * 1024
TIF = re.compile(r"\.(?:tif|tiff)$", re.IGNORECASE)


def api(suffix="", **params):
    query = urlencode({"public_key": SHARE, **params})
    with urlopen(f"{API}{suffix}?{query}", timeout=TIMEOUT) as response:
        return json.load(response)


def items(path="/"):
    offset = 0
    while True:
        page = api(path=path, limit=100, offset=offset)["_embedded"]
        batch = page["items"]
        if not batch:
            return
        for entry in batch:
            if entry["type"] == "dir":
                yield from items(entry["path"])
            else:
                yield entry
        offset += len(batch)
        if offset >= page["total"]:
            return


def file_response(path, byte_range=None):
    # The signed URL is scoped to this request and stays out of the output.
    url = api("/download", path=path)["href"]
    headers = {"Accept-Encoding": "identity"}
    if byte_range:
        headers["Range"] = byte_range
    return urlopen(Request(url, headers=headers), timeout=TIMEOUT)


def probe(path, size):
    limit = min(PROBE_BYTES, size)
    if not limit:
        raise ValueError("Empty file.")
    byte_range = f"bytes=0-{limit - 1}"
    expected = f"bytes 0-{limit - 1}/{size}"
    with file_response(path, byte_range) as response:
        actual = response.headers.get("Content-Range")
        if response.status != 206 or actual != expected:
            print(f"{path}: cannot confirm byte-range reads (HTTP {response.status}).")
            return False
        header = response.read(limit)
        is_tiff = header[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
        if len(header) != limit or not is_tiff:
            raise ValueError("The byte range was incomplete or lacked a TIFF header.")
    print(f"{path}: HTTP 206, read {len(header):,} of {size:,} bytes.")
    return True


class SizedStream:
    """Reject an incomplete source before it reaches the dataset registry."""

    def __init__(self, source, expected):
        self.source = source
        self.remaining = expected

    def read(self, size):
        data = self.source.read(size)
        self.remaining -= len(data)
        if self.remaining < 0 or (not data and self.remaining):
            raise ValueError("Response size differs from the Yandex file catalog.")
        return data


def import_file(entry, sidecar):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.main import MAX_BYTES, save_dataset

    if entry["size"] > MAX_BYTES:
        raise ValueError("File exceeds GEOSTREAM_MAX_BYTES.")
    with ExitStack() as stack:
        source = stack.enter_context(file_response(entry["path"]))
        aux = stack.enter_context(file_response(sidecar["path"])) if sidecar else None
        dataset = save_dataset(SizedStream(source, entry["size"]), entry["name"], aux)
    print(f'Imported {dataset["name"]} as {dataset["id"]} ({dataset["classification"]})')


def raster_entry(path):
    if not path.startswith("/") or not TIF.search(path):
        raise ValueError("Use an exact TIFF path from the official catalog.")
    entry = api(path=path)
    if entry["type"] != "file" or entry["path"] != path:
        raise ValueError("Use an exact TIFF path from the official catalog.")
    return entry


def find_sidecar(path):
    try:
        entry = api(path=path + ".aux.xml")
    except HTTPError as error:
        if error.code == 404:
            return None
        raise
    return entry if entry["type"] == "file" else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    steps = parser.add_subparsers(dest="action", required=True)
    steps.add_parser("list", help="Read the official file catalog without fetching TIFFs.")
    probe_parser = steps.add_parser("probe", help="Read at most 16 KiB from one TIFF.")
    probe_parser.add_argument("path", help="Exact path shown by list.")
    import_parser = steps.add_parser("import", help="Stream only the selected TIFFs into the app data directory.")
    import_parser.add_argument("paths", nargs="+", help="Exact paths shown by list.")
    args = parser.parse_args()

    try:
        if args.action == "list":
            catalog = {entry["path"]: entry for entry in items()}
            for path, entry in sorted(catalog.items()):
                if not TIF.search(path):
                    continue
                sidecar = " + aux.xml" if path + ".aux.xml" in catalog else ""
                print(f'{entry["size"]:>12,}  {path}{sidecar}')
            return 0

        if args.action == "probe":
            return 0 if probe(args.path, raster_entry(args.path)["size"]) else 2
        selected = [raster_entry(path) for path in dict.fromkeys(args.paths)]
        for entry in selected:
            import_file(entry, find_sidecar(entry["path"]))
        return 0
    except HTTPError as error:
        print(f"Yandex returned HTTP {error.code}. Retry the command for a fresh link.", file=sys.stderr)
    except URLError as error:
        print(f"Unable to reach Yandex ({type(error.reason).__name__}).", file=sys.stderr)
    except (OSError, ValueError, KeyError, ImportError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
