# Native beta safety review

**Blocked pending owner review.** AGENTS.md requires read-only operation.
The starting revision includes the [guarded Mode 04 operation](clearing.md).
On 2026-12-29 the owner explicitly retained existing write availability and
blocked the release. This development binary and its AppImage must not be
represented as a read-only build. No control in a launcher, label or hidden
button establishes that guarantee. No new write route is authorized.

- Normal Blood requests pass the service allowlist before dispatch. Linux I/O
  checks query shapes independently. SocketCAN uses standard diagnostics and
  receive flow control. Replay must never open an adapter.
- Guarded simulation is isolated in the temporary Qt harness with a PTY and
  synthetic CAN tests. The existing path is outside the ordinary request API.
  Do not test clearing on a vehicle or infer physical safety from fixtures.
- Before release, obtain owner direction on a separately reviewed capability
  gate that excludes vehicle writes at the transport boundary. Verify negative
  cases in the exact artifact, including direct CLI and internal worker inputs.
  Keep the existing guarded simulation suite independent.
- Treat device replies, worker output and stored payloads as untrusted. A
  local history DB can contain full identifiers. Do not attach databases,
  raw exports, screenshots with identifiers, or live logs to public issues.

## Local review findings

- The CLI rejects conflicting transports, unknown commands, duplicate flags and
  arbitrary worker selections. Demo uses a synthetic identifier and in-memory
  replay. The Qt demo bypasses SQLite history. Its only report file is an
  explicit user save. Launching without demo flags can start USB discovery.
- Normal read scans now distinguish classic code pairs from counted CAN replies
  using [ELM327DS page 32](https://cdn.sparkfun.com/assets/learn_tutorials/8/3/ELM327DS.pdf#page=32).
  Headerless serial framing remains ambiguous if truncated or padded.
  The separate strict preflight still uses its original decoder and can
  interpret a counted packet differently. Resolve and review before release.
- The native connection rejects trigger/view actions. Insert size checks now
  precede writes. Existing permissions remain unchanged. Local SQLite is
  unencrypted and no integrity guarantee is made against another process acting
  as the user. Export redaction cannot identify all personal data in free text.
- Locks coordinate cooperating processes only. Simulated timeouts, cancellation,
  conflicting data, incomplete histories, delayed samples and missed polls
  have regression coverage. These checks cannot establish hardware behavior.
