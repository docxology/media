# Deployment evidence and limits

The workflow associates the Pages artifact with its run attempt and verifies
upload readiness before requesting deployment. Public verification checks the
route response and compares expected size and media type. It hashes every text response and the
smallest manifest entry, breaking size ties by path.

Retries account for transient requests and cached responses. Persistent
mismatch remains a failure and no verification retry starts another deployment.
The route controls establish the observed behavior for the checked build;
they do not establish the scholarly claims of the hosted papers.
