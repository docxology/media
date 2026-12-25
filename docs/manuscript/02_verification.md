# Deployment evidence and limits

The workflow associates the Pages artifact with its run attempt and verifies
upload readiness before requesting deployment. Public verification checks the
route response and compares expected size and media type. It hashes every text response and the
smallest manifest entry, breaking size ties by path.

Retries account for transient requests and cached responses. A verified GET
body supersedes a stale HEAD response. The fifteen-minute verification budget
bounds both new rounds and in-progress attempts. Persistent mismatch remains a
failure and no verification retry starts another deployment.

The verifier validates the manifest and its required inputs before starting
route checks. Missing or malformed configuration, including a manifest without
a compatibility report, writes a failure receipt with the error text instead of
exiting with a traceback.
The route controls establish the observed behavior for the checked build;
they do not establish the scholarly claims of the hosted papers.
