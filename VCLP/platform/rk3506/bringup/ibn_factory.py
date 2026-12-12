#!/usr/bin/env python3
"""P1 SN#00 factory-Linux commissioning; no flash or persistent target writes."""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

NODES = {"A": ("10.77.1.11", "10.77.0.1"), "B": ("10.77.1.12", "10.77.0.2")}
PC = "10.77.1.100"
GADGET = "/sys/kernel/config/usb_gadget/rockchip"
HASH = re.compile(r"[0-9a-f]{64}")
BOOT_WAIT_SECONDS = 120


class AdbNotReady(RuntimeError):
    """A visible transport is not yet ready for shell commands."""


def progress(message):
    print(message, flush=True)


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(args, timeout=30):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    require(p.returncode == 0, f"{args[0]} failed ({p.returncode}): {p.stderr.decode(errors='replace')} {p.stdout.decode(errors='replace')}")
    return p.stdout


def parse_devices(output):
    rows = []
    pending = []
    seen = []
    for line in output.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0] != "List" and not line.startswith("*"):
            match = re.search(r"\btransport_id:(\d+)\b", line)
            seen.append(fields[0])
            if fields[1] != "device" or not match:
                pending.append(f"{fields[0]} ({fields[1]})")
            else:
                rows.append((fields[0], match.group(1)))
    require(len(set(seen)) == len(seen), "Duplicate visible ADB identifiers")
    if pending:
        raise AdbNotReady("ADB not ready: " + ", ".join(pending))
    return rows


def devices(adb, timeout=30):
    return parse_devices(run([adb, "devices", "-l"], timeout=timeout).decode(errors="replace"))


def shell(adb, transport, command):
    return run([adb, "-t", transport, "shell", command])


def cid(adb, transport):
    value = shell(adb, transport, "cat /sys/block/mmcblk0/device/cid | sha256sum").decode().split()[0]
    require(HASH.fullmatch(value), "Invalid eMMC CID hash")
    return value


def name(role):
    return "VCLPRT" + role + "00"


def match_role(adb, role, identities):
    rows = devices(adb)
    matches = [t for s, t in rows if s == name(role)]
    require(len(matches) == 1, f"Missing or ambiguous {name(role)}")
    t = matches[0]
    require(cid(adb, t) == identities[role], f"CID mismatch for {role}")
    return t


def wait_role(adb, role, identities):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        try:
            return match_role(adb, role, identities)
        except RuntimeError:
            time.sleep(1)
    raise RuntimeError(f"{name(role)} did not enumerate with expected CID; inspect SSH/ADB, do not flash")


def save_json(path, obj):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def capture(adb, t, folder):
    folder.mkdir()
    commands = {"uname": "uname -a", "os-release": "cat /etc/os-release", "cpuinfo": "cat /proc/cpuinfo", "meminfo": "cat /proc/meminfo", "iomem": "cat /proc/iomem", "interrupts": "cat /proc/interrupts", "cmdline": "cat /proc/cmdline", "partitions": "fdisk -l /dev/mmcblk0", "dmesg": "dmesg", "factory-device-tree.dts": "dtc -I fs -O dts /proc/device-tree", "network": "ip addr; ip route", "eth0-device": "readlink -f /sys/class/net/eth0/device", "eth1-device": "readlink -f /sys/class/net/eth1/device", "emmc-cid-hash": "cat /sys/block/mmcblk0/device/cid | sha256sum"}
    for i, (key, command) in enumerate(commands.items(), 1):
        progress(f"  Capture {i}/{len(commands)}: {key}")
        data = shell(adb, t, command)
        require(data.strip(), f"Empty capture: {key}")
        (folder / (key if key.endswith('.dts') else key + '.txt')).write_bytes(data)


def pc_config(index, configure):
    require(sys.platform == "win32", "Factory runner currently supports Windows only")
    script = f"$ErrorActionPreference='Stop'; $a=Get-NetAdapter -Physical | Where-Object InterfaceIndex -eq {index}; if (@($a).Count -ne 1 -or $a.Status -ne 'Up') {{throw 'Expected one active physical adapter'}}; if (Get-NetRoute -InterfaceIndex {index} -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue) {{throw 'Adapter has a default route'}}; $a.Name"
    alias = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]).decode(errors="replace").strip()
    require(alias, "No physical adapter alias")
    # Check route overlaps on other interfaces, including VPNs. Ignore default/multicast.
    import ipaddress
    routes = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "Get-NetRoute -AddressFamily IPv4 | ForEach-Object { '{0} {1}' -f $_.InterfaceIndex,$_.DestinationPrefix }"]).decode().splitlines()
    for line in routes:
        i, prefix = line.split()
        net = ipaddress.ip_network(prefix)
        if int(i) != index and net.prefixlen and any(net.overlaps(ipaddress.ip_network(n)) for n in ("10.77.0.0/30", "10.77.1.0/24")):
            raise RuntimeError(f"Conflicting route on interface {i}: {prefix}")
    if configure:
        require(input(f"Set temporary IPv4 on isolated adapter {alias} (index {index})? Type YES: ") == "YES", "Cancelled")
        run(["netsh", "interface", "ipv4", "set", "address", f"name={alias}", "source=static", f"address={PC}", "mask=255.255.255.0", "gateway=none", "store=active"])
    addr = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", f"Get-NetIPAddress -InterfaceIndex {index} -AddressFamily IPv4 | ForEach-Object {{ '{{0}}/{{1}}' -f $_.IPAddress,$_.PrefixLength }}"]).decode().splitlines()
    require(PC + "/24" in addr, "PC address missing; use --configure-pc from elevated shell")


def stage_candidate(rows, role):
    expected = 1 if role == "A" else 2
    require(len(rows) <= expected, f"Unexpected extra ADB devices at {role} stage")
    if len(rows) < expected:
        return None
    if role == "A":
        return rows[0][1]
    require(sum(s == name("A") for s, _ in rows) == 1,
            "RT-A missing or ambiguous; do not enroll RT-B")
    return next(t for s, t in rows if s != name("A"))


def wait_stage(adb, role, timeout=BOOT_WAIT_SECONDS):
    deadline = time.monotonic() + timeout
    last = None
    next_update = 0
    print(f"Waiting up to {timeout}s for RT-{role} USB/ADB enumeration...", flush=True)
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError(f"RT-{role} enumeration timed out after {timeout}s; last state: {last}")
        try:
            rows = devices(adb, timeout=min(5, remaining))
            candidate = stage_candidate(rows, role)
            state = f"{len(rows)} ready ADB device(s)"
            if candidate is not None:
                print(f"RT-{role} candidate detected.", flush=True)
                return rows, candidate
        except (AdbNotReady, subprocess.TimeoutExpired) as exc:
            state = str(exc)
        elapsed = int(timeout - remaining)
        if state != last or elapsed >= next_update:
            progress(f"  {state}; waiting... ({elapsed}/{timeout}s)")
            last = state
            next_update = elapsed + 10
        time.sleep(min(1, max(0, deadline - time.monotonic())))


def provision(adb, role, identities, registry, folder, index, configure_pc):
    require(input(f"Connect only {'RT-A' if role == 'A' else 'new RT-B (keep A powered and connected)'} to USB now, ETH1 to isolated switch. Type {role}: ") == role, "Cancelled")
    rows, t = wait_stage(adb, role)
    if role == "A":
        pc_config(index, configure_pc)
    else:
        a = match_role(adb, "A", identities)
        require(any(s == name("A") and tr == a for s, tr in rows),
                "RT-A transport changed during enumeration; retry safely")
    progress(f"[RT-{role}] Verify physical identity and ETH1 carrier")
    h = cid(adb, t)
    require(h not in [v for k, v in identities.items() if k != role], "CID already enrolled for other role")
    require(role not in identities or identities[role] == h, "Enrolled CID mismatch; inspect physical board")
    require(shell(adb, t, "cat /sys/class/net/eth1/carrier").strip() == b"1", "ETH1 link missing; check RJ45")
    if role not in identities:
        require(input(f"Enroll physically labeled SN#00 RT-{role}, CID hash suffix {h[-12:]}? Type ENROLL: ") == "ENROLL", "Cancelled")
        identities[role] = h
        save_json(registry, identities)
    progress(f"[RT-{role}] Capture factory baseline")
    capture(adb, t, folder / role)
    ip, _ = NODES[role]
    progress(f"[RT-{role}] Configure ETH1 {ip}/24 and check TCP/22")
    shell(adb, t, f"ip addr replace {ip}/24 dev eth1 && ip link set eth1 up")
    with socket.create_connection((ip, 22), timeout=5, source_address=(PC, 0)):
        pass
    # SSH survives USB disconnect. Verify the physical target inside the SSH command.
    cmd = f'''set -e; test "$(cat /sys/block/mmcblk0/device/cid | sha256sum | cut -d ' ' -f 1)" = '{h}'; G={GADGET}; test -f "$G/strings/0x409/serialnumber"; U=$(cat "$G/UDC"); test "$U" = ff740000.usb; if [ "$(cat "$G/strings/0x409/serialnumber")" != '{name(role)}' ]; then echo '' > "$G/UDC"; echo '{name(role)}' > "$G/strings/0x409/serialnumber"; if [ -z "$(cat "$G/UDC")" ]; then echo "$U" > "$G/UDC"; fi; fi; test "$(cat "$G/strings/0x409/serialnumber")" = '{name(role)}'; test "$(cat "$G/UDC")" = "$U"'''
    print(f"SSH to {ip}: authenticate interactively; normal SSH host-key checks apply.")
    require(subprocess.run(["ssh", "-t", f"root@{ip}", cmd]).returncode == 0, "USB rename failed; inspect Ethernet SSH")
    progress(f"[RT-{role}] Verify USB re-enumeration as {name(role)}")
    wait_role(adb, role, identities)
    progress(f"[RT-{role}] PASS: identity, baseline, Ethernet SSH, USB name")
    save_json(folder / f"{role}-provision.json", {"usb_name": name(role), "bulk_ip": ip, "ssh_cid_verified": True, "adb_cid_verified": True})


def tests(adb, identities, folder):
    require(input("Connect ETH0 directly A to B (both ETH1 stay on switch). Type TEST: ") == "TEST", "Cancelled")
    progress("[TEST] Configure direct RT link")
    for role, (ip, rt) in NODES.items():
        progress(f"  RT-{role}: verify identity, configure ETH0 {rt}/30")
        t = match_role(adb, role, identities)
        shell(adb, t, f"ip addr replace {rt}/30 dev eth0 && ip link set eth0 up")
    total = 14
    completed = 0
    def start(label):
        progress(f"[{completed + 1}/{total}] {label} ...")
        return time.monotonic()

    def passed(started, detail):
        nonlocal completed
        completed += 1
        progress(f"  PASS: {detail} ({time.monotonic() - started:.2f}s)")

    for role, (ip, rt) in NODES.items():
        t = match_role(adb, role, identities)
        for iface in ("eth0", "eth1"):
            started = start(f"RT-{role} {iface} link")
            data = shell(adb, t, f"cat /sys/class/net/{iface}/carrier /sys/class/net/{iface}/speed /sys/class/net/{iface}/duplex")
            (folder / f"{role}-{iface}-link.txt").write_bytes(data)
            require(data.split() == [b"1", b"100", b"full"], f"{role} {iface} link not 100/full")
            passed(started, "100 Mbit/s full duplex")
        started = start(f"RT-{role} IPv4 and routes")
        data = shell(adb, t, "ip -4 addr; ip route")
        (folder / f"{role}-network-final.txt").write_bytes(data)
        require(f"{ip}/24".encode() in data and f"{rt}/30".encode() in data, "Missing node IP")
        require(not re.search(rb"^default\b", data, re.M), "Unexpected default route on RT node")
        passed(started, "expected addresses, no default route")
        started = start(f"PC -> RT-{role} TCP/22")
        with socket.create_connection((ip, 22), timeout=5, source_address=(PC, 0)):
            pass
        (folder / f"PC-{role}-tcp22.txt").write_text("PASS\n", encoding="utf-8")
        passed(started, "TCP connected")
        started = start(f"PC -> RT-{role} ICMP (4 probes)")
        data = run(["ping", "-4", "-n", "4", "-w", "1000", ip])
        (folder / f"PC-{role}-ping.txt").write_bytes(data)
        require(len(re.findall(rb"TTL\s*=", data, re.I)) == 4, f"PC ping incomplete: {role}")
        passed(started, "4/4 replies")
        peer = NODES["B" if role == "A" else "A"]
        for iface, target in (("eth0", peer[1]), ("eth1", peer[0])):
            started = start(f"RT-{role} {iface} -> {target} ICMP (10 probes)")
            data = shell(adb, t, f"ping -I {iface} -c 10 {target}")
            (folder / f"{role}-{iface}-ping.txt").write_bytes(data)
            require(re.search(rb"10 packets transmitted, 10 (?:packets )?received, 0% packet loss", data), f"Loss: {role} {iface}")
            rtt = next((line for line in data.decode(errors="replace").splitlines() if "min/avg/max" in line), "")
            passed(started, "10/10 replies; " + rtt if rtt else "10/10 replies")
    progress(f"[TEST] PASS: {completed}/{total} checks")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", default=r"C:\Tools\platform-tools\adb.exe")
    parser.add_argument("--interface-index", type=int)
    parser.add_argument("--output", type=Path, default=Path(r"C:\VCLP-Hardware\SN00"))
    parser.add_argument("--configure-pc", action="store_true")
    parser.add_argument("--test-only", action="store_true", help="Both nodes already named and enrolled")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        assert parse_devices("List of devices attached\nVCLPRTA00 device transport_id:1\n") == [("VCLPRTA00", "1")]
        for output in ("x offline transport_id:1", "x device transport_id:1\nx device transport_id:2"):
            try:
                parse_devices(output)
            except RuntimeError:
                continue
            raise AssertionError("Unsafe list accepted")
        assert name("A") == "VCLPRTA00" and name("B") == "VCLPRTB00"
        assert stage_candidate([], "A") is None
        assert stage_candidate([("factory", "1")], "A") == "1"
        assert stage_candidate([("VCLPRTA00", "1")], "B") is None
        assert stage_candidate([("VCLPRTA00", "1"), ("factory", "2")], "B") == "2"
        for rows, role in (
            ([("a", "1"), ("b", "2")], "A"),
            ([("a", "1"), ("b", "2")], "B"),
            ([("VCLPRTA00", "1"), ("b", "2"), ("c", "3")], "B"),
        ):
            try:
                stage_candidate(rows, role)
            except RuntimeError:
                continue
            raise AssertionError("Unsafe stage accepted")
        # Simulate enumeration delays without a real ADB device or real sleep.
        from unittest.mock import patch
        module = sys.modules[__name__]
        with patch.object(module, "devices", side_effect=[
            [("VCLPRTA00", "1")], AdbNotReady("offline"),
            [("VCLPRTA00", "1"), ("factory", "2")]
        ]), patch.object(time, "sleep"):
            assert wait_stage("fake-adb", "B")[1] == "2"
        with patch.object(module, "devices", return_value=[]), \
                patch.object(time, "monotonic", side_effect=[0, 0, 120, 120]), \
                patch.object(time, "sleep"):
            try:
                wait_stage("fake-adb", "A")
            except RuntimeError as exc:
                assert "timed out" in str(exc)
            else:
                raise AssertionError("Missing timeout")
        print("Parser/name/enumeration self-test PASS (host only)")
        return
    require(args.interface_index is not None, "Specify the isolated physical Windows interface index")
    args.output.mkdir(parents=True, exist_ok=True)
    registry = args.output / "identity.json"
    identities = json.loads(registry.read_text()) if registry.exists() else {}
    require(isinstance(identities, dict) and set(identities) <= set(NODES) and all(isinstance(v, str) and HASH.fullmatch(v) for v in identities.values()) and len(set(identities.values())) == len(identities), "Invalid local identity registry")
    folder = args.output / dt.datetime.now(dt.timezone.utc).strftime("run-%Y%m%dT%H%M%S-%fZ")
    folder.mkdir()
    status = {"assembly": "SN#00", "scope": "factory Linux functional only", "status": "FAIL", "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    started = time.monotonic()
    progress(f"[IBN] SN#00: {'test-only' if args.test_only else 'full commissioning'}")
    progress(f"[IBN] Evidence directory: {folder}")
    try:
        if not args.test_only:
            for role in NODES:
                provision(args.adb, role, identities, registry, folder, args.interface_index, args.configure_pc)
        else:
            pc_config(args.interface_index, args.configure_pc)
        tests(args.adb, identities, folder)
        status["status"] = "PASS"
    except (Exception, KeyboardInterrupt) as exc:
        status["error"] = str(exc) or type(exc).__name__
        raise
    finally:
        status["elapsed_seconds"] = round(time.monotonic() - started, 3)
        progress(f"[IBN] Writing report and SHA-256 manifest ({status['status']}, {status['elapsed_seconds']:.1f}s)")
        save_json(folder / "result.json", status)
        hashes = {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file() and p.name != "SHA256.json"}
        save_json(folder / "SHA256.json", hashes)
        print(f"Evidence: {folder} ({status['status']})")


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        sys.exit(f"IBN stopped: {exc}")
