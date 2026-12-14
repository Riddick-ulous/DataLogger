"""Persistent run numbers for the host recording root."""
from fcntl import flock, LOCK_EX
import json
import os

from services.mdf.native_segments import persist


def reserve_run(parent):
    parent.mkdir(parents=True, exist_ok=True)
    state = parent / 'run-counter.json'
    descriptor = os.open(parent / '.run-counter.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'rb') as guard:
        flock(guard, LOCK_EX)
        if state.is_symlink():
            raise ValueError('Unsafe run counter file')
        try:
            if state.stat().st_size > 128:
                raise ValueError('Invalid run counter file')
            previous = json.loads(state.read_bytes())['last_reserved']
        except FileNotFoundError:
            previous = 0
        if type(previous) is not int or not 0 <= previous < 2**64 - 1:
            raise ValueError('Invalid or exhausted run counter')
        # A pending replacement cannot have been returned to its caller.
        # The lock also excludes a live concurrent writer of this scratch file.
        pending = state.with_suffix('.tmp')
        if pending.is_symlink():
            raise ValueError('Unsafe pending run counter')
        pending.unlink(missing_ok=True)
        number = previous + 1
        persist(state, json.dumps({'last_reserved': number}).encode())
        return number
