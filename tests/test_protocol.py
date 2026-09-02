import pytest

from roadscan.errors import ProtocolError
from roadscan.protocol import (
    decode_dtcs,
    decode_live_value,
    decode_readiness_status,
    decode_supported_pids,
    decode_vin,
    decode_vin_responses,
    require_response,
)


def test_decodes_common_values() -> None:
    rpm = decode_live_value(0x0C, bytes.fromhex("410C1AF8"))
    temp = decode_live_value(0x05, bytes.fromhex("41055A"))
    assert rpm.value == 1726
    assert temp.value == 50
    assert decode_live_value(0x06, bytes.fromhex("410680")).value == 0.0
    assert decode_live_value(0x0E, bytes.fromhex("410E80")).value == 0.0
    assert decode_live_value(0x21, bytes.fromhex("4121000A")).value == 10


def test_decodes_supported_pid_bitmap() -> None:
    assert {0x04, 0x05, 0x0C, 0x0D}.issubset(decode_supported_pids(bytes.fromhex("410018183200")))


def test_decodes_later_supported_pid_bitmap() -> None:
    assert decode_supported_pids(bytes.fromhex("412000000001"), 0x20) == {0x40}


def test_decodes_dtcs_and_vin() -> None:
    dtc = decode_dtcs(bytes.fromhex("4301330000"), "stored")[0]
    assert dtc.code == "P0133"
    assert dtc.description == "Oxygen sensor circuit slow response (Bank 1, Sensor 1)"
    assert (
        decode_vin(bytes.fromhex("490201314847434D383236333341303034333532")) == "1HGCM82633A004352"
    )


def test_invalid_response_is_rejected() -> None:
    with pytest.raises(ProtocolError):
        decode_live_value(0x0C, bytes.fromhex("410D3C"))


def test_truncated_live_value_and_dtc_are_rejected() -> None:
    with pytest.raises(ProtocolError):
        decode_live_value(0x0C, bytes.fromhex("410C1A"))
    with pytest.raises(ProtocolError):
        decode_dtcs(bytes.fromhex("4301"), "stored")


def test_negative_response_is_reported() -> None:
    with pytest.raises(ProtocolError, match="NRC 0x12"):
        require_response([bytes.fromhex("7F0112")], 0x01)


def test_decodes_readiness_status() -> None:
    status = decode_readiness_status(bytes.fromhex("410181050500"))
    assert status.mil_on
    assert status.stored_dtc_count == 1
    assert status.ignition_type == "spark"
    assert status.incomplete_monitors == ("Misfire", "Components")


def test_decodes_fragmented_vin() -> None:
    assert (
        decode_vin_responses(
            [
                bytes.fromhex("490201314847434D"),
                bytes.fromhex("4902023832363333"),
                bytes.fromhex("49020341303034333532"),
            ]
        )
        == "1HGCM82633A004352"
    )


def test_vin_must_be_complete_and_valid() -> None:
    with pytest.raises(ProtocolError):
        decode_vin(bytes.fromhex("490201314847"))
