from roadscan.transports.replay import ReplayTransport


def demo_transport() -> ReplayTransport:
    return ReplayTransport(
        {
            b"\x01\x00": [bytes.fromhex("4100 98183200")],
            b"\x01\x01": [bytes.fromhex("4101 00 00 00 00")],
            b"\x01\x04": [bytes.fromhex("4104 80")],
            b"\x01\x05": [bytes.fromhex("4105 5A")],
            b"\x01\x0b": [bytes.fromhex("410B 2D")],
            b"\x01\x0c": [bytes.fromhex("410C 1AF8")],
            b"\x01\x0d": [bytes.fromhex("410D 3C")],
            b"\x01\x0f": [bytes.fromhex("410F 46")],
            b"\x01\x10": [bytes.fromhex("4110 01F4")],
            b"\x01\x11": [bytes.fromhex("4111 40")],
            b"\x01\x13": [bytes.fromhex("4113 11")],
            b"\x01\x2f": [bytes.fromhex("412F C0")],
            b"\x01\x42": [bytes.fromhex("4142 3150")],
            b"\x03": [bytes.fromhex("43 01 33 00 00")],
            b"\x07": [bytes.fromhex("47 00 00")],
            b"\x0a": [bytes.fromhex("4A 00 00")],
            b"\x09\x02": [bytes.fromhex("4902 01 314847434D383236333341303034333532")],
        }
    )
