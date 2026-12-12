"""Scriptable JSON-lines client for the experimental loopback host adapter."""

import argparse
import json
from pathlib import Path
import sys

from engineering.network.client import Client, RemoteError
from engineering.network.discovery import probe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--discover", action="store_true")
    parser.add_argument("--credentials", type=Path)
    parser.add_argument("--role", choices=("reader", "operator"), default="reader")
    args = parser.parse_args()
    endpoint = args.address, args.port
    if args.discover:
        print(json.dumps(probe(endpoint)))
        return
    if args.credentials is None:
        parser.error("--credentials is required for a control connection")
    credential = json.loads(args.credentials.read_bytes())[args.role]
    with Client(endpoint) as client:
        client.hello(client.call("identify"), credential)
        for line in sys.stdin:
            try:
                request = json.loads(line)
                result = {"result": client.call(request.pop("command"), **request)}
            except RemoteError as error:
                result = {"error": {"code": error.code, "message": str(error)}}
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
