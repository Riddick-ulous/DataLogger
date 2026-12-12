"""Orthogonal Engineering status projection for ICD-11."""

from dataclasses import asdict


def view(*, operating=None, time=None, link=None, deployment=None):
    """Use only the supplied owner observations."""
    return {"operating": operating,
            "health": {"time": None if time is None else asdict(time), "link": link,
                       "deployment": deployment, "logging": None, "power": None}}
