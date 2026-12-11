"""Verify zero-length, classic and FD payloads of the pinned MLSD candidate."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from asammdf import MDF
from mdfreader import Mdf
import numpy as np


def run(binary, path):
    subprocess.run([binary, "--can-edge", path], check=True, timeout=15)
    lengths = (0, 8, 64, 64)
    metadata = {
        "BusChannel": [1, 2, 3, 4], "ID": [289, 290, 291, 292],
        "IDE": [0, 0, 0, 1], "DLC": [0, 8, 15, 15], "DataLength": lengths,
        "EDL": [0, 0, 1, 1], "BRS": [0, 0, 1, 1],
        "ESI": [0, 0, 0, 1], "Dir": [0, 1, 0, 1],
    }
    expected = [bytes((bus * 47 + i * 19) % 256 for i in range(length))
                for bus, length in enumerate(lengths, 1)]
    with MDF(path) as recording:
        for name, values in metadata.items():
            channel = recording.get("CAN_DataFrame." + name, raw=name != "DataLength")
            np.testing.assert_array_equal(channel.samples, values, err_msg=name)
            np.testing.assert_allclose(channel.timestamps, [0.001, 0.002, 0.003, 0.004],
                                       rtol=0, atol=1e-12)
        payload = recording.get("CAN_DataFrame.DataBytes", raw=True).samples
        assert [bytes(row[:length]) for row, length in zip(payload, lengths, strict=True)] == expected
    independent = Mdf(str(path), convert_after_read=False)
    for name, values in metadata.items():
        # MLSD stores a DLC code in DataLength and uses a conversion table.
        if name == "DLC":  # mdfreader represents the shared raw field as DataLength.
            continue
        raw = metadata["DLC"] if name == "DataLength" else values
        np.testing.assert_array_equal(independent.get_channel_data("CAN_DataFrame." + name, raw_data=True),
                                      raw, err_msg=name)
    payload = independent.get_channel_data("CAN_DataFrame.DataBytes", raw_data=True)
    assert [row.tobytes()[:length] for row, length in zip(payload, lengths, strict=True)] == expected
    return {"frames": len(lengths), "payload_bytes": sum(lengths), "lengths": lengths,
            "bytes": path.stat().st_size, "mode": "stock MLSD qualification probe"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        print(json.dumps(run(args.binary.resolve(strict=True), Path(directory) / "edge.mf4"), indent=2))
