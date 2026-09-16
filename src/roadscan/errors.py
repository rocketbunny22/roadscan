class RoadScanError(Exception):
    """Base exception for expected scanner failures."""


class TransportError(RoadScanError):
    """Adapter connection or request/response failure."""


class ProtocolError(RoadScanError):
    """Vehicle response cannot be parsed as the expected OBD-II response."""


class SafetyError(RoadScanError):
    """Operation is not allowed by the active safety policy."""


class ClearCodesOutcomeUnknown(RoadScanError):
    """A clear request may have reached the vehicle but was not acknowledged."""


class ScanCancelledError(RoadScanError):
    """A user cancelled a read-only diagnostic scan."""
