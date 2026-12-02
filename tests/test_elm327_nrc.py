import asyncio
import pytest
from backend.elm327 import ELM327Client, ELM327Error


class FakeStreamWriter:
    def __init__(self, on_write):
        self.written = []
        self.on_write = on_write

    def write(self, data: bytes):
        cmd = data.decode("ascii").strip()
        self.written.append(cmd)
        self.on_write(cmd)

    async def drain(self):
        pass

    def close(self):
        pass

    async def wait_closed(self):
        pass


class FakeStreamReader:
    def __init__(self):
        self.queue: asyncio.Queue[bytes] = asyncio.Queue()

    def push(self, text: str):
        self.queue.put_nowait(text.encode("ascii"))

    async def read(self, _n: int) -> bytes:
        return await self.queue.get()


def test_nrc78_padded_single_and_multiple_pending():
    async def run():
        client = ELM327Client()
        reader = FakeStreamReader()

        def on_write(cmd: str):
            if cmd == "14FFFFFF":
                # Two consecutive padded 7F 14 78 (>16 chars!) followed by positive 54
                reader.push("772037F1478AAAAAAAA\r>")
                reader.push("772037F1478AAAAAAAA\r>")
                reader.push("7720154AAAAAAAAAAAA\r>")

        writer = FakeStreamWriter(on_write)
        client.reader = reader
        client.writer = writer
        client.connected = True

        resp = await client.send_command("14FFFFFF", timeout=1.0)
        assert "7720154" in resp

    asyncio.run(run())


def test_timeout_triggers_prompt_resync():
    async def run():
        client = ELM327Client()
        reader = FakeStreamReader()

        def on_write(cmd: str):
            if cmd == "":
                # Resync CR returns '>'
                reader.push("\r>")
            elif cmd == "ATRV":
                reader.push("12.5V\r>")

        writer = FakeStreamWriter(on_write)
        client.reader = reader
        client.writer = writer
        client.connected = True

        resp1 = await client.send_command("1902FF", timeout=0.05)
        assert resp1 == "TIMEOUT[empty]"
        resp2 = await client.send_command("ATRV", timeout=0.5)
        assert resp2 == "12.5V"

    asyncio.run(run())


def test_timeout_partial_bytes_captured():
    """When some bytes arrive before timeout, send_command returns TIMEOUT[partial=<sanitized>]."""
    async def run():
        client = ELM327Client()
        reader = FakeStreamReader()

        def on_write(cmd: str):
            if cmd == "1902FF":
                # Push partial response (no '>' prompt), so it times out with partial data
                reader.push("772037F")
            elif cmd == " ":
                reader.push("\r>")
            elif cmd == "ATRV":
                reader.push("14.0V\r>")

        writer = FakeStreamWriter(on_write)
        client.reader = reader
        client.writer = writer
        client.connected = True

        resp = await client.send_command("1902FF", timeout=0.05)
        assert resp.startswith("TIMEOUT[partial=")
        assert "772037F" in resp
        assert resp != "TIMEOUT[empty]"
        # Verify adapter recovered
        resp2 = await client.send_command("ATRV", timeout=0.5)
        assert resp2 == "14.0V"

    asyncio.run(run())


def test_timeout_empty_no_bytes():
    """When zero bytes arrive before timeout, send_command returns TIMEOUT[empty]."""
    async def run():
        client = ELM327Client()
        reader = FakeStreamReader()

        def on_write(cmd: str):
            if cmd == " ":
                reader.push("\r>")

        writer = FakeStreamWriter(on_write)
        client.reader = reader
        client.writer = writer
        client.connected = True

        resp = await client.send_command("1902FF", timeout=0.05)
        assert resp == "TIMEOUT[empty]"

    asyncio.run(run())


def test_can_transaction_restores_header_on_exception():
    async def run():
        client = ELM327Client()
        reader = FakeStreamReader()

        def on_write(_cmd: str):
            reader.push("OK\r>")

        client.reader = reader
        client.writer = FakeStreamWriter(on_write)
        client.connected = True

        with pytest.raises(RuntimeError):
            async with client.can_transaction("752", "772"):
                raise RuntimeError("boom")

        assert client.writer.written[-4:] == ["ATFCSM0", "ATAR", "ATAT1", "ATSH7DF"]

    asyncio.run(run())


def test_timeout_resync_idle_uses_at_not_bare_cr():
    async def run():
        client = ELM327Client()
        reader = FakeStreamReader()

        def on_write(cmd: str):
            # When idle, bare space '' produces no prompt; only AT produces OK\r>
            if cmd == "AT":
                reader.push("OK\r>")
            elif cmd == "ATRV":
                reader.push("14.3V\r>")

        client.reader = reader
        client.writer = FakeStreamWriter(on_write)
        client.connected = True

        resp1 = await client.send_command("1902FF", timeout=0.05)
        assert resp1 == "TIMEOUT[empty]"
        assert "AT" in client.writer.written
        resp2 = await client.send_command("ATRV", timeout=0.5)
        assert resp2 == "14.3V"

    asyncio.run(run())


def test_nrc78_followed_by_positive_in_same_buffer_no_extra_wait():
    """Real case: 772037F1978\\n7720759020980101308 must NOT trigger extra NRC78 wait
    and must return the full cleaned response including the 59 02 positive response."""
    async def run():
        client = ELM327Client()
        reader = FakeStreamReader()

        def on_write(cmd: str):
            if cmd == "190209":
                # Real SRS Bosch response: NRC78 followed by positive 59 02 in same buffer
                reader.push("772037F1978\r\n7720759020980101308\r\n>")

        writer = FakeStreamWriter(on_write)
        client.reader = reader
        client.writer = writer
        client.connected = True

        resp = await client.send_command("190209", timeout=3.0)
        # Must NOT be TIMEOUT — the full response arrived with the prompt
        assert "TIMEOUT" not in resp
        # Must contain the positive 59 02 response
        assert "7720759020980101308" in resp
        # Verify _is_nrc78_response returns False for this combined buffer
        assert not ELM327Client._is_nrc78_response(resp)

    asyncio.run(run())


def test_consecutive_empty_timeouts_fail_fast_disconnects():
    """When neither the command nor the AT resync ping gets any bytes twice in a row,
    send_command raises ELM327Error (fail-fast dead Wi-Fi/TCP) and marks connected=False."""
    async def run():
        client = ELM327Client()
        reader = FakeStreamReader()  # Never pushes anything

        def on_write(_cmd: str):
            pass

        client.reader = reader
        client.writer = FakeStreamWriter(on_write)
        client.connected = True

        # 1st command times out with no AT resync -> returns TIMEOUT[empty] and increments counter to 1
        resp1 = await client.send_command("1003", timeout=0.05)
        assert resp1 == "TIMEOUT[empty]"
        assert client.connected is True

        # 2nd consecutive dead timeout -> raises ELM327Error and disconnects immediately
        with pytest.raises(ELM327Error) as exc_info:
            await client.send_command("10C0", timeout=0.05)
        assert "Wi-Fi/TCP" in str(exc_info.value)
        assert client.connected is False

    asyncio.run(run())


def test_initialize_stays_on_atsp6_when_0100_no_data():
    """On Nissan Kicks, initialize() must keep ATSP6 locked and never fall back to ATSP0 when 0100 is NO DATA."""
    async def run():
        client = ELM327Client()
        reader = FakeStreamReader()

        def on_write(cmd: str):
            if cmd == "ATZ":
                reader.push("ELM327 v1.5\r>")
            elif cmd == "ATDP":
                reader.push("ISO 15765-4 (CAN 11/500)\r>")
            elif cmd == "0100":
                reader.push("NO DATA\r>")
            else:
                reader.push("OK\r>")

        client.reader = reader
        client.writer = FakeStreamWriter(on_write)
        client.connected = True

        await client.initialize()
        assert "ATSP6" in client.writer.written
        assert "ATSP0" not in client.writer.written
        assert client.protocol_name == "ISO 15765-4 (CAN 11/500)"

    asyncio.run(run())


def test_set_can_target_enforces_ath1_and_ats0():
    """set_can_target() must re-enforce ATS0 and ATH1 before ATSH to avoid unheaded responses like '59 02 09'."""
    async def run():
        client = ELM327Client()
        reader = FakeStreamReader()

        def on_write(_cmd: str):
            reader.push("OK\r>")

        client.reader = reader
        client.writer = FakeStreamWriter(on_write)
        client.connected = True

        await client.set_can_target("752", "772")
        assert client.writer.written[:5] == ["ATS0", "ATH1", "ATSH752", "ATCRA772", "ATAT0"]

    asyncio.run(run())
