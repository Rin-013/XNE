# Architecture

```mermaid
flowchart TD
 A[Synthetic or recorded observations] --> B[Timestamped features]
 B --> C[Reactive / classical / neural predictor]
 C --> D[Bounded simulated lens]
 D --> E[Metrics and replay]
 F[Future tether observer] -.-> B
 G[Future emulator trace] -.-> B
```

Retain stock AF and mechanical protections. Separate subject recognition, state estimation, prediction, and actuation. Use timestamped samples and account for frame age and lens response. A low-confidence or late model abstains. Proposed target runtime: fixed-size tensors, bounded memory, quantized inference, allocation-free hot loop, latest observation queue, watchdog and stock fallback. The [portable observer](embedded-runtime.md#observation-deadlines) implements latest-frame checks and polled expiry offline. An independent watchdog and stock handoff remain unverified.

The [offline selector](embedded-runtime.md#guest-fallback-in-offline-replay)
compares one estimate with the archived guest request at its scheduled
tick. It never sends a decision to FujiMod or a camera. The
[isolated fit process](embedded-runtime.md#isolating-the-contrast-fit)
receives only the request ID and contrast samples. The guest position
first becomes available at the request itself. Keep that choice local
so a stalled worker cannot hold up the guest.

Synthetic normalized focus position [0,1] is not a physical lens distance or PDAF value. Model features: current noisy observation and two successive differences, prediction horizon. Future replay format: timestamp, sequence ID, lens ID (non-serial), measurement, confidence, focal position if available, exposure, light/motion class, ground truth provenance. No invented camera access.

Future host route: documented live view -> lightweight subject tracking -> overlay and latency measurement. AF-area changes only if explicitly documented, tested and approved. Internal route: offline emulator and evidence first, then prove recovery and available resources.
