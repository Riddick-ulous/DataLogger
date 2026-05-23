from __future__ import annotations

import logging
import queue
import threading
from dataclasses import dataclass
from typing import Any, Optional

from spi_comm.can_transport import CanTransport, CanTransportError, CanTransportUnavailableError
from spi_comm.protocol import CommandId, ResponseCode, decode_request, encode_response
from spi_comm.stm_transport import StmProtocolError, StmTimeoutError

LOGGER = logging.getLogger(__name__)


@dataclass
class _SimulatorEnvelope:
    tx: bytes
    response_queue: "queue.Queue[object]"


class STM32Simulator:
    """Threaded STM32 placeholder that can later host real STM-side logic."""

    def __init__(self, can_transport: Optional[CanTransport] = None):
        self.can_transport = can_transport
        self.rx_queue = queue.Queue()
        self.tx_queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="stm32_simulator", daemon=True)
        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()
        self._logging_enabled = False
        self._filters = []

    @property
    def is_running(self) -> bool:
        return self._thread.is_alive()

    def start(self) -> None:
        if self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="stm32_simulator", daemon=True)
        self._stop_event.clear()
        self._thread.start()
        LOGGER.info("STM32 simulator started")

    def stop(self) -> None:
        if not self._thread.is_alive():
            return
        self._stop_event.set()
        self.rx_queue.put(None)
        self._thread.join(timeout=2.0)
        LOGGER.info("STM32 simulator stopped")
        if self.can_transport:
            try:
                self.can_transport.close()
            except Exception:
                LOGGER.exception("CAN transport close failed")

    def submit(self, tx: bytes, timeout: float = 1.0) -> bytes:
        if not self._thread.is_alive():
            raise StmTimeoutError("STM32 simulator is not running")
        response_queue = queue.Queue(maxsize=1)
        self.rx_queue.put(_SimulatorEnvelope(tx=tx, response_queue=response_queue))
        try:
            result = response_queue.get(timeout=timeout)
        except queue.Empty as exc:
            raise StmTimeoutError("STM32 simulator did not answer in time") from exc
        if isinstance(result, Exception):
            raise result
        return result

    def _run(self) -> None:
        while not self._stop_event.is_set():
            envelope = self.rx_queue.get()
            if envelope is None:
                continue
            try:
                response = self._handle_transfer(envelope.tx)
            except Exception as exc:
                LOGGER.exception("STM32 simulator request failed")
                response = encode_response(ResponseCode.ERROR, message=str(exc))
            envelope.response_queue.put(response)
            self.tx_queue.put(response)

    def _handle_transfer(self, tx: bytes) -> bytes:
        try:
            request = decode_request(tx)
        except Exception as exc:
            raise StmProtocolError(str(exc)) from exc
        if request.command == CommandId.GET_STATUS:
            return self._handle_get_status()
        if request.command == CommandId.START_LOGGING:
            return self._handle_start_logging()
        if request.command == CommandId.STOP_LOGGING:
            return self._handle_stop_logging()
        if request.command == CommandId.SET_CAN_FILTER:
            return self._handle_set_can_filter(request.payload)
        if request.command == CommandId.READ_CAN_FRAME:
            return self._handle_read_can_frame()
        return encode_response(ResponseCode.ERROR, message="unsupported command %s" % request.command)

    def _handle_get_status(self) -> bytes:
        with self._state_lock:
            payload = {
                "logging_enabled": self._logging_enabled,
                "filter_count": len(self._filters),
                "simulator": "stm32",
                "protocol": "placeholder_spi_v1",
            }
        return encode_response(ResponseCode.OK, payload)

    def _handle_start_logging(self) -> bytes:
        with self._state_lock:
            self._logging_enabled = True
            payload = {"logging_enabled": True, "state": "logging"}
        return encode_response(ResponseCode.OK, payload)

    def _handle_stop_logging(self) -> bytes:
        with self._state_lock:
            self._logging_enabled = False
            payload = {"logging_enabled": False, "state": "idle"}
        return encode_response(ResponseCode.OK, payload)

    def _handle_set_can_filter(self, payload: dict[str, Any]) -> bytes:
        entry = {"filter_id": int(payload.get("filter_id", 0)), "mask": int(payload.get("mask", 0))}
        with self._state_lock:
            self._filters.append(entry)
            response = {"accepted": True, "filter_count": len(self._filters)}
            response.update(entry)
        return encode_response(ResponseCode.OK, response)

    def _handle_read_can_frame(self) -> bytes:
        if self.can_transport is None:
            return encode_response(ResponseCode.OK, {"frame": None})
        try:
            frame = self.can_transport.receive_frame(timeout=0.01)
        except CanTransportUnavailableError as exc:
            return encode_response(ResponseCode.ERROR, message=str(exc))
        except CanTransportError as exc:
            return encode_response(ResponseCode.ERROR, message="CAN transport error: %s" % exc)
        if frame is None:
            return encode_response(ResponseCode.OK, {"frame": None})
        return encode_response(
            ResponseCode.OK,
            {
                "frame": {
                    "arbitration_id": frame.arbitration_id,
                    "data_hex": frame.data.hex(),
                    "is_extended_id": frame.is_extended_id,
                }
            },
        )
