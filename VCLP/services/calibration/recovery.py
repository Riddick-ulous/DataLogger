"""Conservative local calibration restart guard over the existing durable audit."""
import json
from uuid import UUID


def recover_requests(path):
    """Return original actors, targets and terminal status; incomplete applies are uncertain."""
    return recover_state(path)[0]


def recover_state(path, initial_revision=None):
    """Derive the last verified working revision from terminal records in audit order."""
    requests = {}
    patch_intents = {}
    verified = set()
    working = initial_revision
    committed = {working} if working is not None else set()
    if not path.exists():
        return requests, working, committed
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
                if initial_revision is not None and (row["base"] != working or
                        status != ("PREPARED" if outcome == "STARTED" else "IN_DOUBT")):
                    raise ValueError("calibration audit is disconnected from the working revision")
                status = "IN_DOUBT"
            elif phase == "VERIFY" and outcome == "SUCCEEDED" and status == "IN_DOUBT":
                verified.add(identity)
            elif phase == "COMMIT" and outcome == "SUCCEEDED":
                if initial_revision is not None and (status != "IN_DOUBT" or identity not in verified):
                    raise ValueError("calibration commit has no verified activation")
                status = "APPLIED"
                working = target
                committed.add(target)
            elif phase == "ABORT" and outcome == "SUCCEEDED":
                status = "ABORTED"
            elif phase == "RECONCILE" and outcome in ("SUCCEEDED", "FAILED"):
                if initial_revision is not None and status != "IN_DOUBT":
                    raise ValueError("calibration reconciliation has no uncertain activation")
                status = "APPLIED" if outcome == "SUCCEEDED" else "ABORTED"
                if status == "APPLIED":
                    working = target
                    committed.add(target)
            elif phase == "PREPARE" and outcome == "SUCCEEDED":
                status = "PREPARED"
            requests[identity] = actor, target, status
    return requests, working, committed
