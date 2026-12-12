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


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(args, timeout=30):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    require(p.returncode == 0, f"{args[0]} failed ({p.returncode}): {p.stderr.decode(errors='replace')} {p.stdout.decode(errors='replace')}")
    return p.stdout


def parse_devices(output):
    rows = []
    for line in output.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0] != "List" and not line.startswith("*"):
            match = re.search(r"\btransport_id:(\d+)\b", line)
            require(fields[1] == "device" and match, "ADB device not ready or transport ID missing")
            rows.append((fields[0], match.group(1)))
    require(len({x[0] for x in rows}) == len(rows), "Duplicate visible ADB identifiers")
    return rows


def devices(adb):
    return parse_devices(run([adb, "devices", "-l"]).decode(errors="replace"))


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
    for key, command in commands.items():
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


def provision(adb, role, identities, registry, folder, index, configure_pc):
    require(input(f"Connect only {'RT-A' if role == 'A' else 'new RT-B (keep A powered and connected)'} to USB now, ETH1 to isolated switch. Type {role}: ") == role, "Cancelled")
    rows = devices(adb)
    if role == "A":
        require(len(rows) == 1, "Exactly one USB/ADB device required at A stage")
        pc_config(index, configure_pc)
        t = rows[0][1]
    else:
        a = match_role(adb, "A", identities)
        require(len(rows) == 2, "Expected A plus exactly one new USB/ADB device")
        t = next(t for _, t in rows if t != a)
    h = cid(adb, t)
    require(h not in [v for k, v in identities.items() if k != role], "CID already enrolled for other role")
    require(role not in identities or identities[role] == h, "Enrolled CID mismatch; inspect physical board")
    require(shell(adb, t, "cat /sys/class/net/eth1/carrier").strip() == b"1", "ETH1 link missing; check RJ45")
    if role not in identities:
        require(input(f"Enroll physically labeled SN#00 RT-{role}, CID hash suffix {h[-12:]}? Type ENROLL: ") == "ENROLL", "Cancelled")
        identities[role] = h
        save_json(registry, identities)
    capture(adb, t, folder / role)
    ip, _ = NODES[role]
    shell(adb, t, f"ip addr replace {ip}/24 dev eth1 && ip link set eth1 up")
    with socket.create_connection((ip, 22), timeout=5, source_address=(PC, 0)):
        pass
    # SSH survives USB disconnect. Verify the physical target inside the SSH command.
    cmd = f'''set -e; test "$(cat /sys/block/mmcblk0/device/cid | sha256sum | cut -d ' ' -f 1)" = '{h}'; G={GADGET}; test -f "$G/strings/0x409/serialnumber"; U=$(cat "$G/UDC"); test "$U" = ff740000.usb; if [ "$(cat "$G/strings/0x409/serialnumber")" != '{name(role)}' ]; then echo '' > "$G/UDC"; echo '{name(role)}' > "$G/strings/0x409/serialnumber"; if [ -z "$(cat "$G/UDC")" ]; then echo "$U" > "$G/UDC"; fi; fi; test "$(cat "$G/strings/0x409/serialnumber")" = '{name(role)}'; test "$(cat "$G/UDC")" = "$U"'''
    print(f"SSH to {ip}: authenticate interactively; normal SSH host-key checks apply.")
    require(subprocess.run(["ssh", "-t", f"root@{ip}", cmd]).returncode == 0, "USB rename failed; inspect Ethernet SSH")
    wait_role(adb, role, identities)
    save_json(folder / f"{role}-provision.json", {"usb_name": name(role), "bulk_ip": ip, "ssh_cid_verified": True, "adb_cid_verified": True})


def tests(adb, identities, folder):
    require(input("Connect ETH0 directly A to B (both ETH1 stay on switch). Type TEST: ") == "TEST", "Cancelled")
    for role, (ip, rt) in NODES.items():
        t = match_role(adb, role, identities)
        shell(adb, t, f"ip addr replace {rt}/30 dev eth0 && ip link set eth0 up")
    for role, (ip, rt) in NODES.items():
        t = match_role(adb, role, identities)
        for iface in ("eth0", "eth1"):
            data = shell(adb, t, f"cat /sys/class/net/{iface}/carrier /sys/class/net/{iface}/speed /sys/class/net/{iface}/duplex")
            (folder / f"{role}-{iface}-link.txt").write_bytes(data)
            require(data.split() == [b"1", b"100", b"full"], f"{role} {iface} link not 100/full")
        data = shell(adb, t, "ip -4 addr; ip route")
        (folder / f"{role}-network-final.txt").write_bytes(data)
        require(f"{ip}/24".encode() in data and f"{rt}/30".encode() in data, "Missing node IP")
        require(not re.search(rb"^default\b", data, re.M), "Unexpected default route on RT node")
        with socket.create_connection((ip, 22), timeout=5, source_address=(PC, 0)):
            pass
        (folder / f"PC-{role}-tcp22.txt").write_text("PASS\n", encoding="utf-8")
        data = run(["ping", "-4", "-n", "4", "-w", "1000", ip])
        (folder / f"PC-{role}-ping.txt").write_bytes(data)
        require(len(re.findall(rb"TTL\s*=", data, re.I)) == 4, f"PC ping incomplete: {role}")
        peer = NODES["B" if role == "A" else "A"]
        for iface, target in (("eth0", peer[1]), ("eth1", peer[0])):
            data = shell(adb, t, f"ping -I {iface} -c 10 {target}")
            (folder / f"{role}-{iface}-ping.txt").write_bytes(data)
            require(re.search(rb"10 packets transmitted, 10 (?:packets )?received, 0% packet loss", data), f"Loss: {role} {iface}")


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
        print("Parser/name self-test PASS (host only)")
        return
    require(args.interface_index is not None, "Specify the isolated physical Windows interface index")
    args.output.mkdir(parents=True, exist_ok=True)
    registry = args.output / "identity.json"
    identities = json.loads(registry.read_text()) if registry.exists() else {}
    require(isinstance(identities, dict) and set(identities) <= set(NODES) and all(isinstance(v, str) and HASH.fullmatch(v) for v in identities.values()) and len(set(identities.values())) == len(identities), "Invalid local identity registry")
    folder = args.output / dt.datetime.now(dt.timezone.utc).strftime("run-%Y%m%dT%H%M%S-%fZ")
    folder.mkdir()
    status = {"assembly": "SN#00", "scope": "factory Linux functional only", "status": "FAIL", "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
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
        save_json(folder / "result.json", status)
        hashes = {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file() and p.name != "SHA256.json"}
        save_json(folder / "SHA256.json", hashes)
        print(f"Evidence: {folder} ({status['status']})")


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        sys.exit(f"IBN stopped: {exc}")
