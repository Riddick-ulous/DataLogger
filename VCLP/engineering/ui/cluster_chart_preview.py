"""Opt-in reuse experiment for the locally supplied ClusterManager chart model.

The two pinned upstream modules remain in their source checkout. This
adapter never searches sys.path or imports the ClusterManager application.
"""

from hashlib import sha256
from pathlib import Path
import sys
from types import ModuleType
from uuid import uuid4

SOURCE_REVISION = "f3cbf1a75549f68ec392381976df2f613d8dfae4"
SOURCE_HASHES = {
    "time_window.py": "f34703beeb490957a6adf5aed1f992dbbfc13eddc016bb0b7b8a5789ca1d569c",
    "chart_analysis.py": "4c3df382ccac7810c6984f2d99802bb602db33fe737c2d5ad0181a5ae8333402",
}


def _load(source, path):
    name = f"_vclp_chart_preview_{uuid4().hex}"
    module = ModuleType(name)
    # dataclasses resolves annotations against the defining module.
    sys.modules[name] = module
    try:
        exec(compile(source, str(path), "exec"), module.__dict__)
    finally:
        del sys.modules[name]
    return module


class ChartPreview:
    def __init__(self, checkout):
        modules = {}
        for filename, digest in SOURCE_HASHES.items():
            path = Path(checkout) / "cluster_manager" / filename
            with path.open("rb") as stream:
                raw = stream.read(65537)
            if sha256(raw).hexdigest() != digest:
                raise ValueError(f"{filename} does not match ClusterManager {SOURCE_REVISION}")
            modules[filename] = raw, path
        self.point = _load(*modules["time_window.py"]).Point
        self.statistics = _load(*modules["chart_analysis.py"]).range_statistics

    def analyse(self, name, samples, start, end):
        # The reader supplies full-resolution observed values and None
        # invalidation markers, independently of any plot decimation.
        points = []
        stamps = set()
        for stamp, value in samples:
            if stamp in stamps:
                raise ValueError("This analysis requires unique timestamps within the selected channel")
            stamps.add(stamp)
            points.append(self.point(stamp, value))
        return self.statistics({name: points}, start, end)[name]
