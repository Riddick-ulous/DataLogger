# BUILD-011C passive CAN RX candidate

Exact recovered builder and C fragment used by the operator SDK build
reported in ../../transport/IBN-011C-CAN-BUILD.md. These are historical
bring-up sources, not a released native HAL. Preserve their bytes and
SHA-256 pins. The existing pinned D:\VCLP\Tools builder/SDK chain is
required; this directory is not a standalone SDK. Copy only if the
destination does not exist, otherwise verify identical bytes. Run on
WSL with the original helper directory and an explicit new --out path.
No flash or deployment occurs during compilation.

The fragment provides a 128-record diagnostic ring, bounded ISR drain
and poll backup, local FIFO-service timestamps, passive silent mode and
op5 readback. Hardware CAN reception, loss attribution, physical timing
and production Signal Store integration remain unqualified. See SDK
warning review in the transport evidence before target activation.
