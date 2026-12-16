"""Wait for stale Pages responses without uploading or deploying again."""

import time
from concurrent.futures import ThreadPoolExecutor

# Pages can serve a cached response for 600 seconds. Allow one final check
# past that point, while reserving time to save the receipt in the 20 min step.
DELAYS = (10, 30, 60, 120, 180, 210)


def verify_routes(entries, check_route, hash_sample, workers, *,
                  sleep=time.sleep, clock=time.monotonic):
    """Check public URLs and retry only stale responses at the same URL."""
    sample = min(entries, key=lambda item: (item["bytes"], item["path"]))
    deadline = clock() + 900
    failures = {}
    sample_result = None
    rounds = []
    pending = list(entries)

    def probe(entry):
        reason = check_route(entry)
        result = None
        if entry["kind"] == "text" or entry == sample:
            result = hash_sample(entry)
            if not result["ok"]:
                problem = f"hash sample: {result['reason']}"
                reason = f"{reason}; {problem}" if reason else problem
        return entry, reason, result

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for delay in (0, *DELAYS):
            if delay:
                if not pending or clock() + delay >= deadline:
                    break
                print(f"Retrying {len(pending)} stale media routes in {delay}s", flush=True)
                sleep(delay)
                if clock() >= deadline:
                    break
            rounds.append(len(pending))
            again = []
            for entry, reason, result in pool.map(probe, pending):
                path = entry["path"]
                if entry == sample:
                    sample_result = result
                if not reason:
                    failures.pop(path, None)
                    continue
                failures[path] = reason
                if "manifest " in reason or reason.startswith("HTTP 404"):
                    again.append(entry)
            pending = again
    return failures, sample_result, rounds
