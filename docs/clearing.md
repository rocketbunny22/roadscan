# Mode 04 safety design

> Release blocked pending [owner safety review](SAFETY_REVIEW.md). This document describes the existing implementation. Do not exercise it on a vehicle in this sprint.

The native dashboard has one write operation. The CLI, replay, general transport
request API and Linux query allowlists stay read-only. No raw payload, actuator,
programming or manufacturer-specific commands are accepted.

An independent design review required stricter checks than an ordinary scan,
which may retain a positive reply even when a second ECU rejects a request.

1. An idle dashboard needs a real adapter, a scan with a VIN, and a stored
   or pending code. Changing the adapter or starting another scan invalidates
   the result. The operator confirms the vehicle is parked with ignition on
   and engine off, reads the data-loss warning and types exactly `CLEAR`.
2. Lock the dashboard against close, cancellation and repeated clicks. Open
   the selected adapter and keep it open through verification. Run and persist
   a fresh scan. Block on an incomplete scan, conflicting vehicle identities,
   changed VIN, missing codes, missing RPM or speed, or any nonzero reading.
   Recheck both motion signals just before sending. The operator remains
   responsible for keeping the vehicle parked and the engine off throughout.
3. Consume a single confirmation in a dedicated Linux operation that accepts
   no payload. Send only `04` via ELM327 or a functional single-frame request on
   standard CAN ID `7DF`. This can affect multiple emissions controllers.
   No retry. Require one or more exact `44` replies. A missing, malformed,
   mixed or negative response means the outcome is unknown. Rescan manually.
4. After acknowledgement, scan again and save the verification result.
   Report incomplete verification, mismatched identity, remaining codes or
   storage failure explicitly. Acknowledgement does not establish a repair.
   Require a new scan and confirmation before another attempt.

A snapshot contains the data RoadScan can read. It cannot back up every
controller record or restore cleared data. Simulated tests are separate from
parked-vehicle validation. See [compatibility](compatibility.md).
