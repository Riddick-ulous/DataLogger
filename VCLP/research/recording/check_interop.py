"""Independent native CAN FD, event and Rust MDF 4.3 acceptance smoke."""
import argparse
import json
from pathlib import Path
import warnings

from asammdf import MDF
from mdfreader import Mdf
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("can", type=Path)
    parser.add_argument("rust", type=Path)
    args = parser.parse_args()
    with MDF(args.can) as recording:
        for name, values in {"BusChannel": [1, 2, 3, 4], "ID": [289, 290, 291, 292],
                             "DLC": [8, 8, 15, 15], "DataLength": [8, 8, 64, 64],
                             "EDL": [0, 0, 1, 1], "BRS": [0, 0, 1, 1]}.items():
            assert recording.get("CAN_DataFrame." + name).samples.tolist() == values, name
        payloads = recording.get("CAN_DataFrame.DataBytes", raw=True).samples
        for bus, (payload, size) in enumerate(zip(payloads, (8, 8, 64, 64), strict=True), 1):
            assert np.all(payload[:size] == bus), bus
        assert [(event.name, event.value) for event in recording.events] == [
            ("ResearchCalibrationMarker", .001)]
    with warnings.catch_warnings(record=True) as messages:
        mdf = Mdf(str(args.can))
        assert mdf.get_channel_data("CAN_DataFrame.ID").tolist() == [289, 290, 291, 292]
    rust = Mdf(str(args.rust))
    ticks = np.arange(4000)
    quality = np.where(ticks % 8 == 0, 9, 1)
    assert np.array_equal(rust.get_channel_data("Signal.Rust"), ticks / 8.)
    assert np.array_equal(rust.get_channel_data("Signal.Rust.Quality"), quality)
    with MDF(args.rust) as recording:
        assert recording.version == "4.30"
        assert np.array_equal(recording.get("Signal.Rust").samples, ticks / 8.)
        assert np.array_equal(recording.get("Signal.Rust.Quality").samples, quality)
    print(json.dumps({"can_fd": "four buses verified with asammdf, IDs also with mdfreader",
                      "marker": "asammdf verified name and timestamp",
                      "can_reader_warnings": sorted({str(item.message) for item in messages}),
                      "rust_mdf43": "all 4000 named values and quality bytes verified by both readers"},
                     indent=2))


if __name__ == "__main__":
    main()
