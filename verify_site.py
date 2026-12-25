"""Verify the deployed media site against its generated manifest."""

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from media_site import validate_name, validate_origin
from propagate import verify_routes

USER_AGENT = "docxology-media-verifier/1.0"
DEFAULT_MANIFEST = "deployed-manifest.json"
DEFAULT_RECEIPT = "/tmp/media-verification-receipt.json"


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, new_url):
        return None


OPENER = urllib.request.build_opener(NoRedirects)


def headers_of(response):
    return {key.lower(): value for key, value in response.headers.items()}


def url_for(page_url, path):
    return f"{page_url}/{urllib.parse.quote(path, safe='/')}"


def request(url, method, *, timeout):
    req = urllib.request.Request(
        url,
        method=method,
        headers={
            "User-Agent": USER_AGENT,
            "Cache-Control": "no-cache",
            "Accept-Encoding": "identity",
        },
    )
    return OPENER.open(req, timeout=timeout)


def header_reason(headers, entry):
    content_type = (
        headers.get("content-type", "").split(";", 1)[0].strip().lower()
    )
    if entry["kind"] == "text":
        allowed = {"text/markdown", "text/plain"}
        expectation = "text/markdown or text/plain"
    else:
        allowed = {"application/pdf"}
        expectation = "application/pdf"
    if content_type not in allowed:
        return f"content-type {content_type or '<missing>'} (expected {expectation})"
    raw_length = headers.get("content-length")
    if raw_length is None:
        return "content-length missing"
    if not raw_length.isdigit():
        return f"content-length {raw_length!r} is not a byte count"
    if int(raw_length) != entry["bytes"]:
        return f"content-length {raw_length} (manifest {entry['bytes']})"
    return None


def _deadline_reached(clock, deadline):
    return deadline is not None and clock() >= deadline


def _backoff(attempt, *, sleep, clock, deadline):
    delay = min(2 ** (attempt - 1), 4)
    if deadline is not None and clock() + delay >= deadline:
        return False
    sleep(delay)
    return True


def check_route(entry, *, page_url, attempts=5, timeout=20.0,
                sleep=time.sleep, clock=time.monotonic, deadline=None):
    url = url_for(page_url, entry["path"])
    reason = "no attempt completed"
    for attempt in range(1, attempts + 1):
        if _deadline_reached(clock, deadline):
            return "verification deadline reached"
        try:
            with request(url, "HEAD", timeout=timeout) as response:
                status = response.status
                headers = headers_of(response)
        except urllib.error.HTTPError as exc:
            reason = f"HTTP {exc.code}"
            location = exc.headers.get("Location") if exc.headers else None
            if location:
                reason += f" (Location: {location})"
        except Exception as exc:
            reason = f"{type(exc).__name__}: {exc}"
        else:
            if status != 200:
                reason = f"HTTP {status}"
            else:
                reason = header_reason(headers, entry)
                if reason is None:
                    return None
        if attempt < attempts and not _backoff(
            attempt, sleep=sleep, clock=clock, deadline=deadline
        ):
            return "verification deadline reached"
    return reason


def hash_sample(entry, *, page_url, attempts=5, timeout=20.0,
                sleep=time.sleep, clock=time.monotonic, deadline=None):
    url = url_for(page_url, entry["path"])
    reason = "no attempt completed"
    for attempt in range(1, attempts + 1):
        if _deadline_reached(clock, deadline):
            return {
                "ok": False,
                "path": entry["path"],
                "reason": "verification deadline reached",
            }
        try:
            with request(url, "GET", timeout=timeout) as response:
                status = response.status
                headers = headers_of(response)
                if status != 200:
                    reason = f"HTTP {status}"
                else:
                    reason = header_reason(headers, entry)
                    if reason is None:
                        digest = hashlib.sha256()
                        total = 0
                        while True:
                            chunk = response.read(1024 * 1024)
                            if not chunk:
                                break
                            total += len(chunk)
                            digest.update(chunk)
                        actual = digest.hexdigest()
                        if total != entry["bytes"]:
                            reason = (
                                f"downloaded {total} bytes "
                                f"(manifest {entry['bytes']})"
                            )
                        elif actual != entry["sha256"]:
                            reason = (
                                f"sha256 {actual} "
                                f"(manifest {entry['sha256']})"
                            )
                        else:
                            return {
                                "ok": True,
                                "path": entry["path"],
                                "bytes": total,
                                "sha256": actual,
                            }
        except urllib.error.HTTPError as exc:
            reason = f"HTTP {exc.code}"
        except Exception as exc:
            reason = f"{type(exc).__name__}: {exc}"
        if attempt < attempts and not _backoff(
            attempt, sleep=sleep, clock=clock, deadline=deadline
        ):
            return {
                "ok": False,
                "path": entry["path"],
                "reason": "verification deadline reached",
            }
    return {"ok": False, "path": entry["path"], "reason": reason}


def validate_manifest(document, page_url):
    if not isinstance(document, dict):
        raise ValueError("manifest must be a JSON object")
    compatibility = document.get("compatibility")
    if not isinstance(compatibility, dict):
        raise ValueError("manifest has no compatibility object")
    media = document.get("media_plane")
    if not isinstance(media, dict):
        raise ValueError("manifest has no media_plane object")
    validate_origin(media.get("base_url"), expected=page_url)
    pdfs = media.get("files")
    if not isinstance(pdfs, list) or not pdfs:
        raise ValueError("media_plane.files must be a non-empty list")
    texts = media.get("text_files")
    if not isinstance(texts, list):
        raise ValueError("media_plane.text_files must be a list")
    seen = set()
    validated = []
    for kind, entries in (("pdf", pdfs), ("text", texts)):
        label = "media_plane.files" if kind == "pdf" else "media_plane.text_files"
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError(f"every {label} entry must be an object")
            path = entry.get("path")
            validate_name(path, kind)
            if path in seen:
                raise ValueError(
                    f"duplicate manifest path across media lists: {path!r}"
                )
            seen.add(path)
            size = entry.get("bytes")
            if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
                raise ValueError(f"invalid byte count for {path!r}: {size!r}")
            digest = entry.get("sha256")
            if (
                not isinstance(digest, str)
                or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)
            ):
                raise ValueError(f"invalid sha256 for {path!r}: {digest!r}")
            validated.append(
                {
                    "path": path,
                    "bytes": size,
                    "sha256": digest,
                    "kind": kind,
                }
            )
    return validated


def run_routes(entries, page_url, *, workers=8, attempts=5, timeout=20.0,
               check=check_route, sample_hash=hash_sample,
               sleep=time.sleep, clock=time.monotonic):
    ordered = sorted(entries, key=lambda entry: entry["path"])

    def head(entry, *, deadline=None, clock=clock):
        return check(
            entry,
            page_url=page_url,
            attempts=attempts,
            timeout=timeout,
            sleep=sleep,
            clock=clock,
            deadline=deadline,
        )

    def digest(entry, *, deadline=None, clock=clock):
        return sample_hash(
            entry,
            page_url=page_url,
            attempts=attempts,
            timeout=timeout,
            sleep=sleep,
            clock=clock,
            deadline=deadline,
        )

    return ordered, verify_routes(
        ordered, head, digest, workers, sleep=sleep, clock=clock
    )


def utc_timestamp():
    now = datetime.now(timezone.utc).replace(microsecond=0)
    return now.isoformat().replace("+00:00", "Z")


def write_receipt(receipt_path, receipt):
    receipt_path = Path(receipt_path)
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def manifest_error_receipt(page_url, manifest_path, error, *, verified_at=None):
    return {
        "schema_version": "1.0",
        "ok": False,
        "verified_at": verified_at or utc_timestamp(),
        "page_url": page_url,
        "manifest": str(manifest_path),
        "error": f"{type(error).__name__}: {error}",
    }


def verification_receipt(document, page_url, manifest_path, entries, failures,
                         sample_result, route_rounds, *, source_sha,
                         artifact_id, verified_at=None):
    declared_pdfs = sum(1 for entry in entries if entry["kind"] == "pdf")
    declared_texts = len(entries) - declared_pdfs
    failed_paths = sorted(failures)
    return {
        "schema_version": "1.0",
        "ok": not failures,
        "verified_at": verified_at or utc_timestamp(),
        "page_url": page_url,
        "manifest": str(manifest_path),
        "manifest_generated_at": document.get("generated_at"),
        "source_commit_at_generation": document.get(
            "source_commit_at_generation"
        ),
        "source_sha": source_sha,
        "artifact_id": artifact_id,
        "compatibility": document["compatibility"],
        "declared": len(entries),
        "declared_pdfs": declared_pdfs,
        "declared_text_files": declared_texts,
        "checked": len(entries),
        "passed": len(entries) - len(failures),
        "failed": len(failures),
        "failures": [
            {"path": path, "reason": failures[path]} for path in failed_paths
        ],
        "hash_sample": sample_result,
        "route_checks_per_round": route_rounds,
        "text_hashes_attempted": declared_texts,
    }


def load_config(environ):
    page_url = str(environ.get("PAGE_URL", "")).strip().rstrip("/")
    if not page_url:
        raise ValueError("PAGE_URL is required")
    source_sha = str(environ.get("SOURCE_SHA", "")).strip()
    if not source_sha:
        raise ValueError("SOURCE_SHA is required")
    raw_artifact_id = str(environ.get("UPLOADED_ARTIFACT_ID", "")).strip()
    if not raw_artifact_id.isdigit() or int(raw_artifact_id) <= 0:
        raise ValueError(
            "UPLOADED_ARTIFACT_ID must be a positive integer: "
            f"{raw_artifact_id!r}"
        )
    return {
        "page_url": page_url,
        "manifest_path": Path(environ.get("MANIFEST_PATH", DEFAULT_MANIFEST)),
        "source_sha": source_sha,
        "artifact_id": int(raw_artifact_id),
        "workers": max(1, int(environ.get("VERIFY_CONCURRENCY", "8"))),
        "attempts": max(1, int(environ.get("VERIFY_ATTEMPTS", "3"))),
        "timeout": max(1.0, float(environ.get("VERIFY_TIMEOUT_SECONDS", "20"))),
    }


def write_failure_receipt(receipt_path, receipt):
    try:
        write_receipt(receipt_path, receipt)
    except OSError as exc:
        print(
            f"FAIL: could not write failure receipt {receipt_path}: {exc}",
            file=sys.stderr,
        )
        return False
    return True


def main(environ=None):
    environ = os.environ if environ is None else environ
    page_url = str(environ.get("PAGE_URL", "")).strip().rstrip("/")
    manifest_path = Path(environ.get("MANIFEST_PATH", DEFAULT_MANIFEST))
    receipt_path = Path(environ.get("RECEIPT_PATH", DEFAULT_RECEIPT))
    try:
        config = load_config(environ)
        document = json.loads(
            config["manifest_path"].read_text(encoding="utf-8")
        )
        entries = validate_manifest(document, config["page_url"])
        entries, (failures, sample_result, route_rounds) = run_routes(
            entries,
            config["page_url"],
            workers=config["workers"],
            attempts=config["attempts"],
            timeout=config["timeout"],
        )
        receipt = verification_receipt(
            document,
            config["page_url"],
            config["manifest_path"],
            entries,
            failures,
            sample_result,
            route_rounds,
            source_sha=config["source_sha"],
            artifact_id=config["artifact_id"],
        )
    except Exception as exc:
        failure = manifest_error_receipt(page_url, manifest_path, exc)
        if not write_failure_receipt(receipt_path, failure):
            return 1
        print(
            f"FAIL: media verification could not complete: {exc}",
            file=sys.stderr,
        )
        print(f"receipt: {receipt_path}", file=sys.stderr)
        return 1

    try:
        write_receipt(receipt_path, receipt)
    except OSError as exc:
        print(
            f"FAIL: could not write receipt {receipt_path}: {exc}",
            file=sys.stderr,
        )
        return 1

    declared_pdfs = receipt["declared_pdfs"]
    declared_texts = receipt["declared_text_files"]
    print(
        f"manifest: {config['manifest_path']} "
        f"({declared_pdfs} PDFs, {declared_texts} text files declared, "
        f"source commit {document.get('source_commit_at_generation')})"
    )
    print(f"deployment: {page_url}")
    if sample_result is None:
        print("hash sample: not attempted", file=sys.stderr)
    elif sample_result["ok"]:
        print(
            f"hash sample: OK {sample_result['path']} "
            f"({sample_result['bytes']} bytes, "
            f"sha256 {sample_result['sha256']})"
        )
    else:
        print(
            f"hash sample: FAILED {sample_result['path']}: "
            f"{sample_result['reason']}",
            file=sys.stderr,
        )
    if failures:
        print(
            f"FAIL: {len(failures)} of {len(entries)} media routes "
            "failed verification",
            file=sys.stderr,
        )
        for path in sorted(failures):
            print(f"  - {path}: {failures[path]}", file=sys.stderr)
        print(f"receipt: {receipt_path}", file=sys.stderr)
        return 1
    print(f"OK: {len(entries)} of {len(entries)} media routes verified")
    print(f"receipt: {receipt_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
