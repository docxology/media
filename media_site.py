"""Build the bounded compatibility site from a verified catalog projection.

Capacity policy: GitHub Pages rejects artifacts larger than 1 GiB
(1,073,741,824 bytes). The builder keeps a 32 MiB safety margin for Pages
service overhead and small future files, so the ceiling is 992 MiB
(1,040,187,392 bytes). Assembly warns once the projected artifact reaches 95%
of the ceiling so capacity can be freed before the next catalog increment.
"""

import hashlib
import json
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

SITE = "https://danielarifriedman.com/"
ORIGIN = "https://docxology.github.io/media"
PAGES_HARD_LIMIT = 1024 * 1024 * 1024
SAFETY_MARGIN = 32 * 1024 * 1024
LIMIT = PAGES_HARD_LIMIT - SAFETY_MARGIN
WARN_FRACTION = 0.95
MIRROR_LIMIT = 256 * 1024


def validate_name(name, kind):
    if (
        not isinstance(name, str)
        or not name.startswith("papers/")
        or any(c in name for c in "\\?#\r\n\0")
        or any(p in ("", ".", "..") for p in name.split("/"))
        or len(name.split("/")) < 3
        or (kind == "pdf" and not name.lower().endswith(".pdf"))
        or (kind == "text" and not re.fullmatch(r"papers/[^/]+/full_text\.md", name))
    ):
        raise ValueError(f"Invalid {kind} path: {name!r}")


def validate_origin(base_url, expected=ORIGIN):
    if not isinstance(base_url, str) or not base_url.startswith("https://"):
        raise ValueError("media_plane.base_url must be an HTTPS URL")
    if base_url != expected:
        raise ValueError(
            f"media_plane.base_url {base_url!r} does not match {expected!r}"
        )


def validate_source(root, entry, kind):
    name = entry["path"]
    validate_name(name, kind)
    path = root / name
    if not path.is_file() or path.resolve() != root.resolve() / name:
        raise ValueError(f"Missing or indirect source: {name}")
    if type(entry["bytes"]) is not int or not 0 < entry["bytes"] == path.stat().st_size:
        raise ValueError(f"Size mismatch: {name}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
            raise ValueError(f"Hash mismatch: {name}")


def text_url(name):
    return SITE + quote(name, safe="/")


def verify_main(entry):
    url = text_url(entry["path"])
    for attempt in range(3):
        try:
            request = Request(url, headers={"Accept-Encoding": "identity"})
            with urlopen(request, timeout=20) as response:
                content = response.read(entry["bytes"] + 1)
                if (response.status == 200 and response.geturl() == url
                        and len(content) == entry["bytes"]
                        and hashlib.sha256(content).hexdigest() == entry["sha256"]):
                    return
        except OSError:
            pass
        if attempt < 2:
            time.sleep(2 ** attempt)
    raise ValueError(f"Exact main-site text not live: {url}")


def assemble(root, site, index, legacy, verify=verify_main):
    document = json.loads((root / "data/pages-artifact-manifest.json").read_text())
    plane = document["media_plane"]
    validate_origin(plane["base_url"])
    pdfs, texts = plane["files"], plane["text_files"]
    if not isinstance(pdfs, list) or not pdfs or not isinstance(texts, list):
        raise ValueError("Invalid media lists")
    planned = {}
    for kind, rows in (("pdf", pdfs), ("text", texts)):
        for entry in rows:
            name = entry["path"]
            if name in planned:
                raise ValueError(f"Duplicate media path: {name}")
            validate_source(root, entry, kind)
            planned[name] = entry

    # Never infer new legacy paths from future papers. Only the previous
    # deployment's current text routes are eligible for a second copy.
    source_texts = {
        p.relative_to(root).as_posix() for p in (root / "papers").glob("*/full_text.md")
    }
    included = {}
    for row in document["included_files"]:
        name = row["path"]
        if re.fullmatch(r"papers/[^/]+/full_text\.md", name):
            if name in included or name in planned:
                raise ValueError(f"Duplicate text path: {name}")
            included[name] = row
    if source_texts != set(included) | {row["path"] for row in texts}:
        raise ValueError("Current text inventory differs from manifest")
    if not legacy or len(set(legacy)) != len(legacy):
        raise ValueError("Empty or duplicate legacy routes")

    pointers = {}
    migrated = []
    for name in legacy:
        validate_name(name, "text")
        if name in planned:
            continue
        if name not in included:
            raise ValueError(f"Missing main-site route for {name}")
        original = included[name]
        validate_source(root, original, "text")
        migrated.append(original)
        row = dict(original)
        if original["bytes"] > MIRROR_LIMIT:
            content = (
                f"[Download the full text]({text_url(name)})\n\n"
                f"Original size in bytes: {original['bytes']}\n\n"
                f"SHA-256: {original['sha256']}\n"
            ).encode()
            pointers[name] = content
            row.update(bytes=len(content), sha256=hashlib.sha256(content).hexdigest())
        planned[name] = row
        texts.append(row)

    size = index.stat().st_size + sum(row["bytes"] for row in planned.values())
    if size > LIMIT:
        raise ValueError(
            f"Media artifact {size} bytes exceeds the {LIMIT}-byte ceiling "
            f"({PAGES_HARD_LIMIT}-byte Pages limit minus a "
            f"{SAFETY_MARGIN}-byte safety margin) by {size - LIMIT} bytes; "
            "free space by dropping a large reserved PDF from "
            "media_plane.files or shrinking the mirrored legacy text set"
        )
    headroom = LIMIT - size
    warn_limit = int(LIMIT * WARN_FRACTION)
    warnings = []
    if size > warn_limit:
        warnings.append(
            f"Media artifact {size} bytes is within {headroom} bytes of the "
            f"{LIMIT}-byte ceiling (warning threshold {warn_limit} bytes)"
        )
        print(f"WARNING: {warnings[-1]}", file=sys.stderr)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(verify, migrated))
    site.mkdir()
    shutil.copyfile(index, site / "index.html")
    for name in planned:
        dest = site / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if name in pointers:
            dest.write_bytes(pointers[name])
        else:
            shutil.copyfile(root / name, dest)
    if sum(p.stat().st_size for p in site.rglob("*") if p.is_file()) != size:
        raise ValueError("Assembled artifact differs from projected size")
    document["compatibility"] = {
        "bytes": size,
        "ceiling": LIMIT,
        "headroom": headroom,
        "warning_threshold": warn_limit,
        "warnings": warnings,
        "main_verified": len(migrated),
        "mirrors": len(migrated) - len(pointers),
        "pointers": sorted(pointers),
    }
    return document


if __name__ == "__main__":
    result = assemble(Path("source"), Path("_site"), Path("index.html"),
                      json.loads(Path("legacy-text.json").read_text()))
    Path("deployed-manifest.json").write_text(json.dumps(result) + "\n")
    print(json.dumps(result["compatibility"]))
