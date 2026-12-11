"""Reconcile reachable MDF4 blocks with physical bytes and fixed records."""
import argparse
from collections import Counter
import json
import mmap
from pathlib import Path
from struct import Struct, unpack_from

HEADER = Struct("<4s4xQQ")
DATA = {b"##DT", b"##DV", b"##DI", b"##SD", b"##DZ", b"##RD"}
FIELDS = ("Quality Type SourceNs SourceSeq Epoch Node Core Task Domain Generation Commit Release "
          "DispatchNs CaptureDroppedBefore Boot0 Boot8 ParameterRevisionPresent "
          "ParameterRevision0 ParameterRevision8 ParameterRevision16 ParameterRevision24").split()


NATIVE_FIELDS = set(FIELDS) | {"CaptureNs", "LostBefore", "RevisionRef", "Local", "Context"}


def audit(path, native=False):
    with path.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if data[:8] != b"MDF     " or data[8:9] != b"4":
            raise ValueError("expected MDF4 identification block")
        blocks, todo = {}, [64]
        while todo:
            offset = todo.pop()
            if offset in blocks:
                continue
            if offset < 64 or offset + HEADER.size > len(data):
                raise ValueError("invalid MDF link")
            kind, length, count = HEADER.unpack_from(data, offset)
            body = offset + HEADER.size + count * 8
            if not kind.startswith(b"##") or not body <= offset + length <= len(data):
                raise ValueError(f"invalid block at {offset}")
            links = unpack_from(f"<{count}Q", data, offset + HEADER.size)
            blocks[offset] = kind, length, body, links
            todo.extend(link for link in links if link)

        sizes, counts, layout, physical = Counter(), Counter(), Counter(), Counter()
        end = 64
        padding = unexplained = 0
        for offset, (kind, length, body, _) in sorted(blocks.items()):
            if offset < end:
                raise ValueError("overlapping MDF blocks")
            gap = data[end:offset]
            if any(gap):
                unexplained += len(gap)
            else:
                padding += len(gap)
            end = offset + length
            sizes[kind.decode()] += length
            counts[kind.decode()] += 1
            if kind in DATA:
                physical["data_block_headers"] += body - offset
                physical["data_block_payloads"] += end - body
        gap = data[end:]
        if any(gap):
            unexplained += len(gap)
        else:
            padding += len(gap)

        value_count = 0
        for _, (kind, _, body, links) in blocks.items():
            if kind != b"##CG":
                continue
            cycles = unpack_from("<Q", data, body + 8)[0]
            record_bytes, invalidation = unpack_from("<II", data, body + 24)
            layout["Invalidation"] += invalidation * cycles
            covered = 0
            channel, visited = links[1], set()
            while channel:
                if channel in visited:
                    raise ValueError("cycle in channel chain")
                visited.add(channel)
                tag, _, cn, cnlinks = blocks[channel]
                if tag != b"##CN":
                    raise ValueError("expected CN")
                channel_type, _, _, bit_offset, offset, bits = unpack_from("<4BII", data, cn)
                _, name_len, name_body, _ = blocks[cnlinks[2]]
                name = data[name_body:cnlinks[2] + name_len].split(b"\0", 1)[0].decode("utf-8")
                if channel_type not in (3, 6):  # virtual master / virtual data
                    suffix = name.rsplit(".", 1)[-1]
                    if channel_type == 2:
                        label = "MasterTime"
                    elif suffix in (NATIVE_FIELDS if native else FIELDS):
                        label = suffix
                    else:
                        label = "UserPayload"
                        value_count += cycles
                    if bit_offset + bits > (record_bytes - offset) * 8:
                        raise ValueError("channel outside data record")
                    layout[label] += bits * cycles
                    covered += bits
                channel = cnlinks[0]
            layout["UnmappedRecordBits"] += (record_bytes * 8 - covered) * cycles

        return dict(file=path.name, bytes=len(data), identification_bytes=64,
                    alignment_bytes=padding, unexplained_bytes=unexplained,
                    blocks=dict(sizes), block_counts=dict(counts), physical_data=dict(physical),
                    fixed_layout_bits=dict(layout), user_values=value_count)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--native", action="store_true", help="classify native A/B metadata channels")
    args = parser.parse_args()
    files = [file for path in args.paths
             for file in (sorted(path.glob("segment_*.mf4")) if path.is_dir() else [path])]
    rows = [audit(file, native=args.native) for file in files]
    totals = dict(files=len(rows), bytes=sum(row["bytes"] for row in rows),
                  user_values=sum(row["user_values"] for row in rows),
                  unexplained_bytes=sum(row["unexplained_bytes"] for row in rows),
                  identification_bytes=sum(row["identification_bytes"] for row in rows),
                  alignment_bytes=sum(row["alignment_bytes"] for row in rows))
    for key in ("blocks", "block_counts", "physical_data", "fixed_layout_bits"):
        aggregate = Counter()
        for row in rows:
            aggregate.update(row[key])
        totals[key] = dict(aggregate)
    totals["bytes_per_value"] = totals["bytes"] / totals["user_values"] if totals["user_values"] else None
    content = json.dumps(dict(total=totals, files=rows), indent=2)
    if args.out:
        args.out.write_text(content + chr(10))
    print(json.dumps(totals, indent=2))


if __name__ == "__main__":
    main()
