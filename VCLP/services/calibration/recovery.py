"""Conservative local calibration restart guard over the existing durable audit."""
import json
from uuid import UUID


def recover_requests(path):
    """Return original actors, targets and terminal status; incomplete applies are uncertain."""
    requests = {}
    patch_intents = {}
    if not path.exists():
        return requests
    with path.open(encoding="utf-8") as journal:
        for line in journal:
            row = json.loads(line)
            identity = UUID(row["transaction"])
            phase, outcome = row["phase"], row["outcome"]
            if phase == "STAGE" and outcome == "SUCCEEDED":
                if identity in requests:
                    raise ValueError("duplicate transaction in calibration audit")
                requests[identity] = (row["actor"], row["target"], "STAGED")
                if row.get('request_sha256') and row.get('requested_base'):
                    patch_intents[identity] = row['requested_base'], row['request_sha256']
            if identity not in requests or outcome == "REJECTED":
                continue
            actor, target, status = requests[identity]
            if phase == "PREPARE" and outcome == "STARTED":
                intent = row.get('requested_base'), row.get('request_sha256')
                if status != "STAGED" or actor != row["actor"] or patch_intents.get(identity) != intent:
                    raise ValueError("calibration audit rebase does not match the staged patch")
                target = row["target"]
            if (actor, target) != (row["actor"], row["target"]):
                raise ValueError("calibration audit identity changed")
            if phase == "ACTIVATE":
                status = "IN_DOUBT"
            elif phase == "COMMIT" and outcome == "SUCCEEDED":
                status = "APPLIED"
            elif phase == "ABORT" and outcome == "SUCCEEDED":
                status = "ABORTED"
            elif phase == "RECONCILE" and outcome in ("SUCCEEDED", "FAILED"):
                status = "APPLIED" if outcome == "SUCCEEDED" else "ABORTED"
            elif phase == "PREPARE" and outcome == "SUCCEEDED":
                status = "PREPARED"
            requests[identity] = actor, target, status
    return requests
