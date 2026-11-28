from backend.obd_protocol import reassemble_isotp_detailed, strip_can_header_and_reassemble


def test_single_frame_with_padding():
    raw = "772037F1422AAAAAAAA"
    payloads = strip_can_header_and_reassemble(raw, expected_rx="772")
    assert payloads == ["7F1422"]


def test_multiframe_wraparound_2f_to_20():
    # 120 bytes payload (0x078 = 120 bytes) -> 6 bytes in FF + 17 CFs (7 bytes each) -> wraps 2F -> 20 -> 21
    data = bytes(range(120)).hex().upper()
    ff = f"7721078{data[:12]}"
    rest = data[12:]
    lines = [ff]
    seq = 1
    for i in range(0, len(rest), 14):
        chunk = rest[i : i + 14].ljust(14, "A")
        lines.append(f"7722{seq:X}{chunk}")
        seq = (seq + 1) & 0x0F
    raw = "\n".join(lines)
    res = reassemble_isotp_detailed(raw, expected_rx="772")
    assert res["errors"] == []
    assert res["payloads"] == [data]


def test_multiframe_rejects_truncated():
    raw = "7721014490201334E31\n77221435035414438"
    res = reassemble_isotp_detailed(raw, expected_rx="772")
    assert res["payloads"] == []
    assert any("incompleta" in e for e in res["errors"])


def test_multiframe_rejects_out_of_order():
    raw = "772100A590480101389\n772220101F190AAAA"
    res = reassemble_isotp_detailed(raw, expected_rx="772")
    assert res["payloads"] == []
    assert any("fuera de orden" in e for e in res["errors"])


def test_strict_expected_rx_filters_stray_and_unheaded():
    raw = "764045902FF00\n410C1AF8\n772075902FF80101389"
    payloads = strip_can_header_and_reassemble(raw, expected_rx="772")
    assert payloads == ["5902FF80101389"]
