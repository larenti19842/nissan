"""
Async TCP client for ELM327 WiFi OBD-II adapters (default 192.168.0.10:35000).
Handles initialization, CAN header switching, ISO-TP flow control for UDS,
and clean prompt-delimited framing.
"""

import asyncio
from contextlib import asynccontextmanager
import re
from typing import Optional


class ELM327Error(Exception):
    pass


class ELM327Client:
    def __init__(self, host: str = "192.168.0.10", port: int = 35000):
        self.host = host
        self.port = port
        self.reader: Optional[asyncio.StreamReader] = None
        self.writer: Optional[asyncio.StreamWriter] = None
        self.connected: bool = False
        self.adapter_version: str = ""
        self.protocol_name: str = ""
        self._consecutive_empty_timeouts: int = 0
        self._lock = asyncio.Lock()
        self._tx_lock = asyncio.Lock()

    async def connect(self, host: Optional[str] = None, port: Optional[int] = None, timeout: float = 5.0) -> dict:
        if host:
            self.host = host
        if port:
            self.port = port

        await self.disconnect()

        try:
            self.reader, self.writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port),
                timeout=timeout,
            )
            self.connected = True
            self._consecutive_empty_timeouts = 0
        except Exception as e:
            self.connected = False
            raise ELM327Error(f"No se pudo conectar a {self.host}:{self.port} ({e})")

        try:
            init_log = await self.initialize()
            return {
                "connected": True,
                "host": self.host,
                "port": self.port,
                "adapter_version": self.adapter_version,
                "protocol": self.protocol_name,
                "init_log": init_log,
            }
        except Exception as e:
            await self.disconnect()
            raise ELM327Error(f"Conectado por TCP pero falló la inicialización ELM327: {e}")

    async def disconnect(self):
        self.connected = False
        self._consecutive_empty_timeouts = 0
        if self.writer:
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass
        self.reader = None
        self.writer = None

    async def initialize(self) -> list[dict]:
        """Standard ELM327 initialization optimized for Nissan CAN (ISO 15765-4 11-bit 500kbps)."""
        log = []
        cmds = [
            ("ATZ", 2.5),    # Reset adapter
            ("ATE0", 1.5),   # Echo off
            ("ATL0", 1.5),   # Linefeeds off
            ("ATS0", 1.5),   # Spaces off (cleaner hex parsing)
            ("ATH1", 1.5),   # Headers on (needed for multi-module CAN IDs)
            ("ATAL", 1.5),   # Allow long (>7 byte) messages
            ("ATAT1", 1.2),  # Adaptive timing on
            ("ATSTFF", 1.2), # Max P2 ECU timeout (~1020ms) for slow SRS/body modules
            ("ATSP6", 2.0),  # Try ISO 15765-4 CAN (11 bit, 500 kbaud) first (Nissan Kicks)
            ("ATDP", 1.5),   # Describe protocol
        ]
        for cmd, t in cmds:
            resp = await self.send_command(cmd, timeout=t)
            log.append({"cmd": cmd, "resp": resp})
            if cmd == "ATZ":
                self.adapter_version = resp.replace("ATZ", "").strip() or "ELM327"
            elif cmd == "ATDP":
                self.protocol_name = resp

        # Quick bus check; if ATSP6 fails to talk to ECM, fall back to ATSP0 (Auto)
        test = await self.send_command("0100", timeout=3.0)
        log.append({"cmd": "0100", "resp": test})
        if any(err in test for err in ("UNABLE TO CONNECT", "NO DATA", "ERROR")):
            await self.send_command("ATSP0", timeout=2.0)
            test2 = await self.send_command("0100", timeout=4.0)
            dp = await self.send_command("ATDP", timeout=1.5)
            self.protocol_name = dp
            log.append({"cmd": "ATSP0 -> 0100", "resp": f"{test2} ({dp})"})

        return log

    async def _flush_rx(self):
        """Drain any stale bytes in the TCP stream before issuing a new command."""
        if not self.reader:
            return
        while True:
            try:
                stale = await asyncio.wait_for(self.reader.read(1024), timeout=0.005)
                if not stale:
                    break
            except asyncio.TimeoutError:
                break
            except Exception:
                break

    async def _read_until_prompt(self, timeout: float, buf_out: Optional[bytearray] = None) -> str:
        buf = buf_out if buf_out is not None else bytearray()
        deadline = asyncio.get_event_loop().time() + timeout
        while True:
            remaining = deadline - asyncio.get_event_loop().time()
            if remaining <= 0:
                raise asyncio.TimeoutError()
            chunk = await asyncio.wait_for(self.reader.read(1024), timeout=remaining)
            if not chunk:
                self.connected = False
                raise ELM327Error("Conexión cerrada por el scanner WiFi")
            buf.extend(chunk)
            if b">" in buf:
                break
        return buf.decode("ascii", errors="ignore")

    @staticmethod
    def _clean_response(text: str, clean_cmd: str) -> str:
        text = text.replace(">", "").replace("\r", "\n")
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if lines and lines[0].upper() == clean_cmd:
            lines = lines[1:]
        lines = [ln for ln in lines if not ln.startswith("SEARCHING")]
        return "\n".join(lines).strip()

    async def _resync_prompt(self) -> bool:
        """
        On timeout, cleanly recover '>' without sending bare CR (which repeats the last UDS command
        if the adapter had just returned to prompt): send a single space to abort any active CAN wait,
        and only send 'AT\\r' if no '>' arrived within 0.4s.
        Returns True if the adapter returned a '>' prompt, False if resync timed out or failed.
        """
        if not self.writer or not self.reader:
            return False
        resync_ok = False
        try:
            self.writer.write(b" ")
            await self.writer.drain()
            try:
                await self._read_until_prompt(0.4)
                resync_ok = True
            except asyncio.TimeoutError:
                self.writer.write(b"AT\r")
                await self.writer.drain()
                try:
                    await self._read_until_prompt(0.8)
                    resync_ok = True
                except asyncio.TimeoutError:
                    resync_ok = False
        except Exception:
            resync_ok = False
        await self._flush_rx()
        return resync_ok

    @staticmethod
    def _is_nrc78_response(cleaned: str) -> bool:
        """Detect UDS 7F <SID> 78 (ResponsePending) only when the LAST CAN frame is NRC 78.
        When a final positive/negative response already arrived after the 7F xx 78 in the
        same buffer (e.g. '772037F1978\\n7720759020980101308'), return False so we don't
        enter unnecessary extra waits.
        Uses raw line inspection (not ISO-TP reassembly) to avoid being affected by NRC78 filters."""
        lines = [ln.strip().replace(" ", "").upper() for ln in cleaned.splitlines() if ln.strip()]
        # Find the last line that looks like a CAN frame (starts with 7xx)
        last_frame = None
        for ln in reversed(lines):
            if len(ln) >= 5 and ln[0] == "7" and all(c in "0123456789ABCDEF" for c in ln):
                last_frame = ln
                break
        if not last_frame or len(last_frame) < 9:
            return False
        # Extract payload after 3-char CAN ID: check if it's 03 7F xx 78 (with or without padding)
        payload = last_frame[3:]
        if len(payload) >= 8 and payload[:2] == "03" and payload[2:4] == "7F" and payload[6:8] == "78":
            return True
        return False

    async def send_command(self, cmd: str, timeout: float = 3.0) -> str:
        if not self.connected or not self.reader or not self.writer:
            raise ELM327Error("Scanner no conectado")

        async with self._lock:
            clean_cmd = cmd.strip().upper()
            partial_buf = bytearray()
            prev_cleaned = ""
            try:
                await self._flush_rx()
                self.writer.write((clean_cmd + "\r").encode("ascii"))
                await self.writer.drain()

                raw_text = await self._read_until_prompt(timeout, buf_out=partial_buf)
                cleaned = self._clean_response(raw_text, clean_cmd)

                # Bounded loop for UDS 7F <SID> 78 (ResponsePending): up to 5 consecutive 78s (~20s cap)
                start_ts = asyncio.get_event_loop().time()
                pending_count = 0
                while self._is_nrc78_response(cleaned) and pending_count < 5:
                    if asyncio.get_event_loop().time() - start_ts >= 20.0:
                        break
                    pending_count += 1
                    prev_cleaned = cleaned
                    partial_buf = bytearray()
                    extra_text = await self._read_until_prompt(5.0, buf_out=partial_buf)
                    extra_cleaned = self._clean_response(extra_text, clean_cmd)
                    if extra_cleaned:
                        cleaned = extra_cleaned
                    else:
                        break

                self._consecutive_empty_timeouts = 0
                return cleaned
            except asyncio.TimeoutError:
                partial_raw = partial_buf.decode("ascii", errors="ignore")
                partial_clean = self._clean_response(partial_raw, clean_cmd)
                combined = "\n".join(x for x in (prev_cleaned, partial_clean) if x)
                sanitized = re.sub(r"[\r\n\t]+", " | ", combined).strip()
                resync_ok = await self._resync_prompt()
                if sanitized:
                    self._consecutive_empty_timeouts = 0
                    return f"TIMEOUT[partial={sanitized}]"
                if resync_ok:
                    self._consecutive_empty_timeouts = 0
                    return "TIMEOUT[empty]"
                self._consecutive_empty_timeouts += 1
                if self._consecutive_empty_timeouts >= 2:
                    self.connected = False
                    if self.writer:
                        try:
                            self.writer.close()
                        except Exception:
                            pass
                    self.reader = None
                    self.writer = None
                    raise ELM327Error(
                        "Se perdió la conexión Wi-Fi/TCP con el ELM327 (sin respuesta a ping AT). "
                        "Verifica que Windows siga en el Wi-Fi del adaptador y vuelve a conectar."
                    )
                return "TIMEOUT[empty]"
            except ELM327Error:
                raise
            except Exception as e:
                self.connected = False
                raise ELM327Error(f"Error de comunicación TCP: {e}")

    @asynccontextmanager
    async def can_transaction(self, tx_id: str, rx_id: Optional[str] = None):
        """Serialize a multi-step CAN transaction and always restore 7DF default headers in finally."""
        async with self._tx_lock:
            await self.set_can_target(tx_id, rx_id)
            try:
                yield
            finally:
                try:
                    await self.reset_can_target()
                except Exception:
                    pass

    async def set_can_target(self, tx_id: str, rx_id: Optional[str] = None, flow_control: bool = True):
        """Configure ELM327 TX header, RX filter, ISO-TP flow control, and disable adaptive timing for UDS module queries."""
        await self.send_command(f"ATSH{tx_id}", timeout=1.0)
        if rx_id:
            await self.send_command(f"ATCRA{rx_id}", timeout=1.0)
        else:
            await self.send_command("ATAR", timeout=1.0)
        # Disable adaptive timing so the ELM327 waits the full ATSTFF (~1.02s) after NRC 7F xx 78
        await self.send_command("ATAT0", timeout=1.0)
        if flow_control:
            # Explicit Flow Control so multi-frame UDS responses work cleanly on most adapters
            await self.send_command(f"ATFCSH{tx_id}", timeout=1.0)
            await self.send_command("ATFCSD300000", timeout=1.0)
            await self.send_command("ATFCSM1", timeout=1.0)
        else:
            # Fallback to ELM327 automatic flow control (ATFCSM0) for picky clones
            await self.send_command("ATFCSM0", timeout=1.0)

    async def reset_can_target(self):
        """Restore default OBD-II broadcast header (7DF), automatic RX filtering, and adaptive timing."""
        await self.send_command("ATFCSM0", timeout=1.0)
        await self.send_command("ATAR", timeout=1.0)
        await self.send_command("ATAT1", timeout=1.0)
        await self.send_command("ATSH7DF", timeout=1.0)

    @staticmethod
    def is_error_response(resp: str) -> bool:
        upper = resp.upper()
        return any(
            err in upper
            for err in ("NO DATA", "CAN ERROR", "UNABLE TO CONNECT", "STOPPED", "TIMEOUT", "BUS INIT", "?")
        ) or not upper.strip()
