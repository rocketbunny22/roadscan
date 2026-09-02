from roadscan.transports.replay import ReplayTransport


def demo_transport() -> ReplayTransport:
    return ReplayTransport({
        b"\x01\x00": [bytes.fromhex("4100 18183200")],
        b"\x01\x04": [bytes.fromhex("4104 80")],
        b"\x01\x05": [bytes.fromhex("4105 5A")],
        b"\x01\x0B": [bytes.fromhex("410B 2D")],
        b"\x01\x0C": [bytes.fromhex("410C 1AF8")],
        b"\x01\x0D": [bytes.fromhex("410D 3C")],
        b"\x01\x0F": [bytes.fromhex("410F 46")],
        b"\x01\x10": [bytes.fromhex("4110 01F4")],
        b"\x01\x11": [bytes.fromhex("4111 40")],
        b"\x01\x2F": [bytes.fromhex("412F C0")],
        b"\x01\x42": [bytes.fromhex("4142 3150")],
        b"\x03": [bytes.fromhex("43 01 33 00 00")],
        b"\x07": [bytes.fromhex("47 00 00")],
        b"\x0A": [bytes.fromhex("4A 00 00")],
        b"\x09\x02": [bytes.fromhex("4902 01 314847434D383236333341303034333532")],
    })

