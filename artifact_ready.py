"""Wait for this upload to appear in the current run before deploying Pages."""

import json
import os
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def list_uploads(run_id, name):
    endpoint = (
        f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}"
        f"/actions/runs/{run_id}/artifacts?{urlencode({'name': name})}"
    )
    request = Request(
        endpoint,
        headers={
            "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def wait_for_upload(
    run_id, attempt, sha, artifact_id, *, fetch=list_uploads, sleep=time.sleep
):
    """Poll metadata only. Never retry a Pages deployment request here."""
    if min(run_id, attempt, artifact_id) <= 0:
        raise ValueError("Expected a positive run, attempt and upload ID")
    name = f"github-pages-{run_id}-{attempt}"
    reason = "not listed"
    for delay in (5, 2, 4, 8, 15, 20):
        sleep(delay)
        try:
            data = fetch(run_id, name)
        except HTTPError as exc:
            if exc.code not in (408, 429, 500, 502, 503, 504):
                raise
            reason = f"HTTP {exc.code}"
        except OSError as exc:
            reason = type(exc).__name__
        else:
            items = data["artifacts"]
            if (
                not isinstance(items, list)
                or data["total_count"] != len(items)
                or len(items) > 1
            ):
                raise ValueError(f"Ambiguous artifact listing for {name}")
            if items:
                item = items[0]
                if (
                    item["name"] != name
                    or item["id"] != artifact_id
                    or item["workflow_run"]["id"] != run_id
                    or item["workflow_run"]["head_sha"] != sha
                    or item["expired"] is not False
                ):
                    raise ValueError(
                        f"Upload {artifact_id} is expired or differs from {name} at {sha}"
                    )
                if item["size_in_bytes"] > 0:
                    # deploy-pages reads via the Actions artifact service, not REST.
                    # Give that separate listing time to catch up, too.
                    sleep(6)
                    print(
                        f"Ready: {name}, ID {artifact_id}, {item['size_in_bytes']} bytes"
                    )
                    return
                reason = "size is zero"
            else:
                reason = "not listed"
        print(f"Waiting for {name} ({reason})", flush=True)
    raise TimeoutError(
        f"Upload {artifact_id} for {name} unavailable ({reason}). Check the upload and rerun."
    )


if __name__ == "__main__":
    wait_for_upload(
        int(os.environ["GITHUB_RUN_ID"]),
        int(os.environ["GITHUB_RUN_ATTEMPT"]),
        os.environ["GITHUB_SHA"],
        int(os.environ["UPLOADED_ARTIFACT_ID"]),
    )
