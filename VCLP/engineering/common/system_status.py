"""Orthogonal Engineering status projection for ICD-11."""

from dataclasses import asdict


def view(*, operating=None, time=None, link=None, deployment=None):
    """Use only the supplied owner observations."""
    clock = None if time is None else asdict(time) | {"domain": str(time.domain), "master": str(time.master)}
    return {"operating": operating,
            "health": {"time": clock, "link": link,
                       "deployment": deployment, "logging": None, "power": None}}
