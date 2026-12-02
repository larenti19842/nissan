import asyncio
from backend.nissan_uds import (
    _enter_extended_session,
    _parse_19_04_snapshot,
    _parse_19_06_extended_data,
    parse_19_01_dtc_count,
    parse_19_03_snapshot_ids,
    parse_19_0a_supported_dtcs,
    parse_uds_19_02_dtcs,
)


def test_parse_19_02_multiple_dtcs_and_all_8_status_bits():
    # Two DTCs: B0010-13 (status 0xFF) + B0011-1A (status 0x24 = Pending + TestFailedSinceLastClear)
    raw = "772100B5902FF801013FF\n7722180111A24AAAAAA"
    dtcs, mask = parse_uds_19_02_dtcs(raw, expected_rx="772")
    assert mask == "FF"
    assert len(dtcs) == 2
    assert dtcs[0]["code"] == "B0010-13"
    assert len(dtcs[0]["status_bits"]) == 8
    assert dtcs[1]["code"] == "B0011-1A"
    assert "PendingDTC" in dtcs[1]["status_bits"]
    assert "TestFailedSinceLastClear" in dtcs[1]["status_bits"]


def test_parse_19_0a_19_03_19_04_19_06():
    sup = parse_19_0a_supported_dtcs("772100B590AFF801013\n772218980111300", expected_rx="772")
    assert sup["availability_mask_hex"] == "0xFF"
    assert len(sup["b0010_entries"]) == 1 and len(sup["b0011_entries"]) == 1

    sids = parse_19_03_snapshot_ids("77206590380101301", expected_rx="772")
    assert sids == [{"code": "B0010-13", "dtc_hex": "801013", "record_num": "0x01"}]

    snap = _parse_19_04_snapshot("772100A590480101389\n772210101F190", expected_rx="772")
    assert snap[0]["record_num"] == "0x01" and snap[0]["num_dids"] == 1 and snap[0]["first_did_hint"] == "F190"

    ext = _parse_19_06_extended_data("7721008590680101389\n772210107", expected_rx="772")
    assert ext[0]["record"] == "0x01" and ext[0]["first_byte_dec"] == 7


def test_enter_extended_session_fallback_to_10_c0():
    class MockClient:
        @staticmethod
        def is_error_response(_r):
            return False

        async def send_command(self, cmd, timeout=1.5):
            if cmd == "1003":
                return "772037F1012AAAAAAAA"  # SubFunctionNotSupported
            if cmd == "10C0":
                return "7720250C0AAAAAAAAAA"
            return "NO DATA"

    sub = asyncio.run(_enter_extended_session(MockClient(), expected_rx="772"))
    assert sub == "C0"


def test_inspect_srs_deep_partial_reachability_when_session_ok_and_1902_fails():
    from backend.elm327 import ELM327Client
    from backend.nissan_uds import inspect_srs_deep

    class PartialSrsClient:
        @staticmethod
        def is_error_response(r: str) -> bool:
            return ELM327Client.is_error_response(r)

        async def set_can_target(self, _tx, _rx, flow_control=True):
            pass

        async def reset_can_target(self):
            pass

        async def send_command(self, cmd: str, timeout: float = 3.0) -> str:
            if cmd == "1003":
                return "772025003"
            if cmd.startswith("1902"):
                return "TIMEOUT"
            if cmd == "22F187":
                # Part number ASCII "988205RB0A" (10 bytes -> 62 F1 87 + 10B = 13B = 0D)
                return "772100D62F18739383832\n77221303552423041"
            if cmd == "190A":
                return "77207590AFF80101300"
            return "NO DATA"

    res = asyncio.run(inspect_srs_deep(PartialSrsClient(), tx="752", rx="772"))
    assert res["reachable"] is True
    assert res["tx"] == "752" and res["rx"] == "772"
    assert res["session_used"] == "10 03"
    assert any(item["did"] == "F187" and item["value"] == "988205RB0A" for item in res["ecu_info"])
    assert "warning" in res and len(res["debug_attempts"]) == 2


def test_parse_19_01_dtc_count_single_dtc():
    """Parse 59 01 FF 01 00 01 → 1 DTC, format 0x01, mask 0xFF."""
    raw = "772065901FF010001"
    info = parse_19_01_dtc_count(raw, expected_rx="772")
    assert info["availability_mask_hex"] == "0xFF"
    assert info["dtc_format_hex"] == "0x01"
    assert info["dtc_count"] == 1
    assert len(info["supported_status_bits"]) > 0


def test_parse_19_01_dtc_count_zero():
    """Parse 59 01 FF 01 00 00 → 0 DTCs."""
    raw = "772065901FF010000"
    info = parse_19_01_dtc_count(raw, expected_rx="772")
    assert info["dtc_count"] == 0


def test_parse_19_01_nrc_returns_empty():
    """NRC 7F 19 12 should return empty dict."""
    raw = "772037F1912"
    info = parse_19_01_dtc_count(raw, expected_rx="772")
    assert info == {}


def test_inspect_srs_deep_early_stop_skips_remaining_candidates():
    """When 752/772 confirms session (50 03), inspect_srs_deep should NOT probe 770/778 or 768/76C."""
    from backend.elm327 import ELM327Client
    from backend.nissan_uds import inspect_srs_deep

    probed_targets = []

    class EarlyStopClient:
        @staticmethod
        def is_error_response(r: str) -> bool:
            return ELM327Client.is_error_response(r)

        async def set_can_target(self, tx, rx, flow_control=True):
            probed_targets.append((tx, rx))

        async def reset_can_target(self):
            pass

        async def send_command(self, cmd: str, timeout: float = 3.0) -> str:
            if cmd == "1003":
                return "772025003"
            if cmd.startswith("1902") or cmd.startswith("1901"):
                return "TIMEOUT[empty]"
            if cmd == "190A":
                return "TIMEOUT[empty]"
            if cmd == "1903":
                return "TIMEOUT[empty]"
            if cmd == "1001":
                return "NO DATA"
            if cmd == "3E00":
                return "772027E00"
            if cmd.startswith("22"):
                return "NO DATA"
            return "OK"

    res = asyncio.run(inspect_srs_deep(EarlyStopClient(), tx=None, rx=None))
    # Should be reachable via session confirmation fallback
    assert res["reachable"] is True
    assert res["tx"] == "752"
    assert res["rx"] == "772"
    # Verify only 752/772 was probed, not 770/778 or 768/76C
    target_txs = {t[0] for t in probed_targets}
    assert "770" not in target_txs, "Should NOT have probed 770/778 after 752/772 confirmed session"
    assert "768" not in target_txs, "Should NOT have probed 768/76C after 752/772 confirmed session"


def test_real_nrc78_plus_5902_decodes_b0010_13_with_mask_09():
    """Regression test with REAL capture from Nissan Kicks 2022 Bosch ACU 0285015638:
    772037F1978 (NRC ResponsePending) followed by 7720759020980101308 (59 02 09 80 10 13 08).
    Must decode B0010-13 with availability_mask=0x09 and status=0x08 (ConfirmedDTC, NOT TestFailed)."""
    raw = "772037F1978\n7720759020980101308"
    dtcs, avail_mask = parse_uds_19_02_dtcs(raw, expected_rx="772")
    assert avail_mask == "09", f"Expected availability mask '09', got '{avail_mask}'"
    assert len(dtcs) == 1
    dtc = dtcs[0]
    assert dtc["code"] == "B0010-13"
    assert dtc["confirmed"] is True
    assert dtc["test_failed"] is False  # status 0x08 & mask 0x09 = 0x08; bit 0 is off
    assert dtc["status_hex"] == "0x08"


def test_nrc78_filtered_from_isotp_reassembly():
    """The NRC78 single frame (03 7F 19 78) must be filtered out during ISO-TP reassembly
    so it doesn't appear as a spurious payload alongside the real 59 02 response."""
    from backend.obd_protocol import strip_can_header_and_reassemble
    raw = "772037F1978\n7720759020980101308"
    payloads = strip_can_header_and_reassemble(raw, expected_rx="772")
    # 7F1978 must NOT be in payloads; only 59020980101308 should be
    assert not any("7F1978" in p for p in payloads), f"NRC78 frame leaked into payloads: {payloads}"
    assert any("590209" in p for p in payloads), f"Expected 59 02 payload not found: {payloads}"


def test_probe_and_read_module_rejects_unheaded_response():
    """Regression from real Scan 5: an unheaded '59 02 09' (when ATH0/ATS1 leaked) must NOT produce
    a false positive reachable=True with dtcs=[]."""
    from backend.elm327 import ELM327Client
    from backend.nissan_uds import probe_and_read_module

    class UnheadedClient:
        @staticmethod
        def is_error_response(r: str) -> bool:
            return ELM327Client.is_error_response(r)

        async def set_can_target(self, _tx, _rx, flow_control=True):
            pass

        async def send_command(self, cmd: str, timeout: float = 2.5) -> str:
            if cmd == "1003":
                return "50 03"
            if cmd.startswith("1902"):
                return "59 02 09"
            return "NO DATA"

    mod = {"id": "ABS", "name": "ABS / VDC", "tx": "740", "rx": "760", "alt_tx": None, "alt_rx": None, "notes": "test"}
    res = asyncio.run(probe_and_read_module(UnheadedClient(), mod))
    assert res["reachable"] is False


def test_parse_19_04_real_kicks_snapshot_extracts_inferred_did_1000():
    """Real Kicks Bosch ACU 19 04 snapshot: 01 02 1000 00B1F5 1001 0F -> u24 45557 [INFERIDO]."""
    raw = "7721010590480101308\n772210102100000B1F5\n7722210010F"
    records = _parse_19_04_snapshot(raw, expected_rx="772")
    assert len(records) == 1
    rec = records[0]
    assert rec["record_num"] == "0x01"
    assert rec["num_dids"] == 2
    assert rec["first_did_hint"] == "1000"
    assert rec["did_1000_hex"] == "00B1F5"
    assert rec["did_1000_u24"] == 45557
    assert "[INFERIDO]" in rec["did_1000_note"]


def test_clear_module_dtcs_uds_retries_with_tester_present_on_no_data():
    """When first 14FFFFFF gets NO DATA, clear_module_dtcs_uds retries with 3E00 and succeeds on 0x54."""
    from backend.elm327 import ELM327Client
    from backend.nissan_uds import clear_module_dtcs_uds

    class RetryClearClient:
        def __init__(self):
            self.cmds = []
            self.clear_calls = 0

        @staticmethod
        def is_error_response(r: str) -> bool:
            return ELM327Client.is_error_response(r)

        async def set_can_target(self, _tx, _rx, flow_control=True):
            pass

        async def reset_can_target(self):
            pass

        async def send_command(self, cmd: str, timeout: float = 3.0) -> str:
            self.cmds.append(cmd)
            if cmd == "1003":
                return "772025003"
            if cmd == "14FFFFFF":
                self.clear_calls += 1
                if self.clear_calls == 1:
                    return "NO DATA"
                return "772037F1478\n7720154"
            if cmd == "3E00":
                return "772027E00"
            return "OK"

    client = RetryClearClient()
    res = asyncio.run(clear_module_dtcs_uds(client, "SRS", confirm_srs_clear=True))
    assert res["success"] is True
    assert client.clear_calls == 2
    assert "3E00" in client.cmds


def test_parse_obd_readiness_0101_ready_and_incomplete():
    from backend.obd_protocol import parse_obd_readiness_0101

    ready = parse_obd_readiness_0101("7E80641010007E500")
    assert ready["ok"] is True
    assert ready["mil_on"] is False
    assert ready["dtc_count"] == 0
    assert ready["incomplete_count"] == 0
    assert ready["vtv_ready"] is True
    assert len(ready["monitors"]) == 8

    inc = parse_obd_readiness_0101("7E80641018107E504")
    assert inc["ok"] is True
    assert inc["mil_on"] is True
    assert inc["dtc_count"] == 1
    assert inc["incomplete_count"] == 1
    assert inc["vtv_ready"] is False
    evap = next(m for m in inc["monitors"] if "EVAP" in m["name"])
    assert evap["ready"] is False
