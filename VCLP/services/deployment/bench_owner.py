"""Local development bench ownership; no network or activation API of its own."""
from contextlib import contextmanager
import errno
import os
from pathlib import Path
from uuid import uuid4

from services.deployment.physical_ram import PhysicalRamDeployment, RamRuntime
from services.deployment.staging import ComponentStaging


@contextmanager
def exclusive_bench_owner(registry):
    """Hold an OS lock for this enrollment directory, not for one journal.

    All local mutation-capable services must use the same enrolled registry
    directory. Never unlink the lock file: another process may hold its inode.
    This is not a distributed lock and cannot fence legacy direct CLI use.
    """
    registry = Path(registry).resolve(strict=True)
    if not registry.is_file():
        raise ValueError('Enrollment registry must be a file')
    path = registry.parent / '.rk3506-bench-owner.lock'
    with path.open('a+b') as handle:
        if handle.tell() == 0:
            handle.write(b'\0')
            handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise RuntimeError('Physical bench already has a local owner') from error
            raise
        # Closing the descriptor releases the lock, including on process exit.
        yield uuid4().hex


class BenchStaging(ComponentStaging):
    """Only Windows development omits directory fsync; data fsync is inherited."""
    def _sync_directory(self):
        if os.name != 'nt':
            super()._sync_directory()


@contextmanager
def open_ram_owner(registry, journal, link, components, *, authorize, admit,
                   wait=120, runtime_wait=120):
    """Compose the existing RAM coordinator under the local bench lock.

    The caller provides real authorization and admission (actor, raw, staging).
    Keep the context open for the entire owner lifetime. No permissive default.
    """
    registry = Path(registry).resolve(strict=True)
    if registry != Path(link.registry).resolve(strict=True):
        raise ValueError('Transport and owner enrollment registry differ')
    if not callable(authorize) or not callable(admit):
        raise TypeError('Authorization and admission providers required')
    journal = Path(journal).resolve()
    if journal in {registry, registry.parent / '.rk3506-bench-owner.lock'}:
        raise ValueError('RAM journal must not replace enrollment or lock')
    with exclusive_bench_owner(registry) as incarnation:
        active = True
        def read_incarnation():
            return incarnation if active else None
        def bound_admit(actor, raw):
            if not active:
                raise RuntimeError('Physical bench owner is closed')
            return admit(actor, raw, staging)
        journal.parent.mkdir(parents=True, exist_ok=True)
        staging = BenchStaging(journal.parent / 'components', components)
        owner = PhysicalRamDeployment(journal, authorize=authorize, admit=bound_admit,
                                      runtime=RamRuntime(link, staging, wait=wait,
                                                         runtime_wait=runtime_wait),
                                      read_incarnation=read_incarnation)
        try:
            yield owner
        finally:
            active = False
