"""Generate exact proposed record size budgets. MB/GB are decimal."""
import json


def budget(record_bytes, groups_per_second):
    rate = record_bytes * groups_per_second
    return dict(record_bytes=record_bytes, records_per_second=groups_per_second,
                bytes_per_second=rate, hourly_bytes=rate * 3600, window_60s_bytes=rate * 60)


def main():
    rows = []
    for group in (1, 16, 32, 64, 128, 256, 512, 1024):
        for width in (1, 2, 4, 8):
            for layout, record in (("A", 60 + group * (width + 2)),
                                   ("B", 16 + group * (width + 50))):
                rows.append(dict(layout=layout, group=group, width=width,
                                 bytes_per_value=record / group,
                                 **budget(record, 2_048_000 // group)))
    # Illustrative offered reserves, not VCLP acceptance rates or CAN claims.
    reserve = dict(raw_bytes_s=20_000 * 112, system_bytes_s=76 * 112,
                   calibration_and_events_bytes_s=1000 * 192)
    programs = {
        "capacity_32768x1": 64 * (60 + 512 * 6),
        "fast_1024x2000": 2000 * (60 + 1024 * 6),
        "mixed": 500 * (60 + 256 * 6) + 10 * 32 * (16 + 32 * 54),
    }
    # Physical MDF overhead observed in native A fixtures, plus a linear
    # estimate for the mixed case. Five seconds is only a sizing candidate.
    segment_metadata = {
        "capacity_32768x1": 20_711_624 - 2 * 64 * (60 + 512 * 6),
        "fast_1024x2000": 124_712_384 - 20_000 * (60 + 1024 * 6),
        "mixed": 1_280 * 618,
    }
    scenarios = {}
    for key, user in programs.items():
        metadata_rate = (segment_metadata[key] + 4) // 5
        total = user + sum(reserve.values()) + metadata_rate
        scenarios[key] = dict(user_bytes_s=user, **reserve, nominal_bytes_s=total,
                              metadata_per_segment_estimate=segment_metadata[key],
                              nominal_metadata_bytes_s=metadata_rate,
                              padded_bytes_s=(5 * total + 3) // 4,
                              padded_60s_bytes=75 * total, padded_180s_bytes=225 * total,
                              padded_hour_bytes=4500 * total,
                              parallel_io_bytes_s=(5 * total + 3) // 4 + 30_000_000)
    print(json.dumps(dict(record_matrix=rows, scenario_budgets=scenarios), indent=2))


if __name__ == "__main__":
    main()
