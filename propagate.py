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

    def stale(reason):
        return bool(reason) and (
            reason.startswith("HTTP 404") or "(manifest " in reason
        )

    def probe(entry):
        if clock() >= deadline:
            return entry, "verification deadline reached", None, False
        reason = check_route(entry, deadline=deadline, clock=clock)
        retry = stale(reason)
        result = None
        if entry["kind"] == "text" or entry == sample:
            result = hash_sample(entry, deadline=deadline, clock=clock)
            if result["ok"]:
                # A verified GET body supersedes a stale or cached HEAD.
                reason = None
                retry = False
            else:
                retry = retry or stale(result["reason"])
                problem = f"hash sample: {result['reason']}"
                reason = f"{reason}; {problem}" if reason else problem
        return entry, reason, result, retry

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
            for entry, reason, result, retry in pool.map(probe, pending):
                path = entry["path"]
                if entry == sample:
                    sample_result = result
                if not reason:
                    failures.pop(path, None)
                    continue
                failures[path] = reason
                if retry:
                    again.append(entry)
            pending = again
    return failures, sample_result, rounds
