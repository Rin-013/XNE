# FocusNet fixed-point runtime

An original portable C99 inference kernel for the existing 4–16–16–1 synthetic predictor. It is not camera firmware, and it uses no peripheral or device APIs.

- 336 signed INT8 weights; 33 INT32 Q12 biases; three per-layer shift bytes (plus compiler-dependent struct padding).
- 336 dense multiply-accumulates per prediction; Q12 signed activations; 64-bit accumulators and saturating conversion; 33-entry sigmoid table with linear interpolation.
- Explicit scratch arrays total 66 bytes; actual stack usage, code size and cycles must be measured for the eventual compiler/ABI.
- C/Python integer parity is checked on randomized and extreme inputs. A floating-point fixture checks approximation error, not trained-model accuracy.
- No heap, dynamic allocations, clock manipulation or device writes.
- Scalar C first. NEON backend is a future task after verified target support. Do not infer camera performance from host or QEMU.

Train and export from the repository root:
```sh
python -m pip install -r requirements-ml.txt
python -m xne.train --epochs 12 --output artifacts/focusnet.pt
python -m xne.export_fixed artifacts/focusnet.pt
python -m unittest discover -s tests -v
```

Export writes a local C header and reports held-out synthetic float/fixed output differences and closed-loop metrics vs reactive/velocity. A model with poor tracking or quantization errors is rejected by the research lead; no real AF claim follows from the fixture.

Future: profile memory/latency on real target under separately authorized temporary execution. Measure p50/p95/p99/max latency, stack, free RAM, deadline interference, power/thermal effects and fallback. For 60-signal AF model, define the exact observed signal schema before changing input dimensionality.

## Observation deadlines

The portable [observer](../runtime/observer.h) holds at most one frame
and one normalized Q12 estimate. It has no device access. Its sole output
is a reading for offline evaluation. No camera firmware participates in
the host test.

1. Initialize one observer per stream with a positive maximum age and a
   confidence threshold in 1–4096. Both are caller inputs. The project
   has no calibrated values for the X-H1. Confidence refers to input
   quality and must come from outside FocusNet.
2. A single owner serializes all calls and samples the same monotonic
   clock when handling each event. Supply increasing capture times and
   increasing nonzero sequence numbers. Save the original sequence with
   each job. A newer frame immediately clears the older estimate even if
   the new frame fails validation. Only start inference if `xne_offer`
   accepts the frame.
3. Submit the prediction or a nonzero failure code through `xne_finish`.
   A newer frame supersedes pending work. Late or duplicate completions
   cannot revive an old estimate. A valid completion may contain zero.
4. Call `xne_poll` at use time. Only `XNE_READY` has an estimate. Every
   other status means abstain, including when capture age reaches the
   limit. Discard any previously displayed suggestion. A subsequent
   valid frame can recover after a transient failure.
5. Manual abort and clock reversal latch `XNE_ABORTED`. Drain workers and
   discard old events before explicitly initializing another session.
   Otherwise reused sequence numbers could match an old completion.

Polling must continue independently of the worker. If the owner also
stalls, this code cannot clear an external display or interrupt work.
It supplies neither an independent watchdog nor a verified path back to
stock AF. Calibrated input confidence, physical bounds and rate limits,
hardware recovery and actual deadline margins remain unresolved.

### Virtual X-H1 replay

The [timing rows](../evidence/xh1-af-observer-timing.csv) match the
[20 saved decisions](../evidence/xh1-af-observer.json) by run and request
tick. The capture time used here is the **newest** simulated contrast
frame read before the approach decision. Some estimates also depend on
older points. One simulated frame spans 800,000 ticks. The replay offers
the observation at its read tick, supplies the existing contrast estimate
at the decision tick and polls at the request tick. It maps virtual
positions 0–2048 to Q12 and assumes full confidence to isolate age.
These are replay assumptions. No estimates go back to the guest.

| Maximum age in simulated frames | Raw estimates kept / 8 | Contrast-checked estimates kept / 3 |
|---:|---:|---:|
| 8 | 0 | 0 |
| 9 | 7 | 3 |
| 10 | 7 | 3 |
| 17 | 8 | 3 |

The newest frames read by the guest were already 8.13–16.07 periods old
at request time. The simulator produced a [later output](evaluation.md#how-late-can-a-reversal-be-seen)
without an observed guest read. It cannot refresh an old fit.
A wider deadline permits older proposals and cannot reveal motion during
the [blind interval](evaluation.md#results-on-archived-virtual-scans).
There is no evidence that nine frames is an acceptable age. Establish
whether fresher measurements are available before relying on predictions.

### Build and measurement

Run the C tests and replay without a checkpoint, then optionally use a
locally generated header from the export above for the host benchmark.

```sh
python -m unittest discover -s tests -p test_fixed.py -v
cc -std=c99 -O2 -Wall -Wextra -Werror -Iruntime -Iartifacts \
  tools/benchmark_observer.c runtime/observer.c runtime/focusnet.c \
  -o artifacts/benchmark_observer
artifacts/benchmark_observer
```

Runtime revision `c5320ed`, M2, Darwin 27.2.0 arm64, Apple clang 21.0.0
and Python 3.13.7. The observer occupied 40 bytes, a reading 24 bytes
and the model 472 bytes on the Mac. The trained header SHA-256 was
`dd56a656030e4e1867e435197a9fdf01d375ddded676d6875da8a9d1b33d9968`.
The host test also passed AddressSanitizer and UndefinedBehaviorSanitizer
with the trained weights.

The benchmark times offer, prediction, completion and poll together
using the raw monotonic host clock. With seed 64101 and 1,000 warmups,
100,000 synthetic calls produced median 208 ns, p95 291 ns, p99 292 ns
and maximum observed 19,542 ns. The output sum 202815029 matched the
Python fixed-point reference. This single run includes timer overhead.
Simulated event ticks are independent of elapsed time. The test excludes
input acquisition, queuing and image processing and cannot establish
worst-case latency.

For the existing Cortex-A7 compile check, Apple clang with
`-target arm-none-eabi -mcpu=cortex-a7 -mfpu=vfpv4 -mfloat-abi=hard -std=c99 -O2 -ffreestanding -fstack-usage`
produced the following standalone objects with no undefined symbols.

| Object | Code bytes | Read-only data bytes | Unwind bytes | Largest compiler-reported stack frame |
|---|---:|---:|---:|---:|
| observer | 1020 | 0 | 40 | 32 bytes |
| focusnet | 1832 | 66 | 8 | 188 bytes |

These are unlinked object measurements. The stack figures exclude caller
state, interrupts and system services. The ARM objects were not executed
locally. The build does not verify a camera ABI, memory budget or CPU
availability.

### Optional zero-motion correction

`xne_predict_motion` wraps one `xne_predict` call. It reduces the
predicted displacement for small net changes across two periods.
The output equals the current position for zero net change and the raw
prediction from 64 Q12 units onward. A reversal back to the starting
position also has zero net change. Check freshness separately. When
starting or resetting a track the replay pads unavailable increments
with zeros, so the first prediction holds the current observation.
The Q12 displacement rounds halves away from zero. The replay then
rounds the final normalized position to virtual units with ties to even.
The raw API remains the default. See the
[stopped and moving controls](evaluation.md#zero-motion-results).

The C and Python integer results matched on 132,321 feature vectors
in the corrected replay. Both delays (1605 and 1919 in Q12 after
horizon scaling) preserved all 4,097 constant positions. The host
sanitizer run also checked 1,387 varying inputs with seed 74115.
On the M2 with the same benchmark and weights as above, five alternating
100,000-call runs at `-O2` gave 125 ns median for both paths. In the
final set, p95 was 125 ns raw and 167 ns corrected. The largest observed
times were 18,667 and 27,917 ns. Clock granularity and host scheduling
limit the interpretation. Append `--motion` to the benchmark command
above to exercise the wrapper. Output sums were 202815029 and 203040957,
matching independent Python calculations. The Cortex-A7 compile check
reported a 32-byte wrapper stack frame in addition to the predictor's
188-byte frame. No target code was executed.

### Five-slot observer replay

[The portable line fit](../runtime/fit5.h) uses up to five evenly
spaced capture slots, including the newest. Mark missing transport
slots with −1. Clear the entire history on a delivered invalid input.
With just one valid point the estimate is that position. Otherwise the
fit extrapolates to the requested horizon from capture, reflects at the
virtual bounds and rounds to the nearest integer with ties to even.
Positions are in virtual units from 0 to 2048. The function alone
does not enforce freshness or confidence.

[The C replay](../tests/fit_replay.c) passes the estimate multiplied
by two to the Q12 observer. It assumes immediate processing after
delivery, no reordering, a known deadline and a 1,200,000 tick expiry.
An absent transmission leaves the previous result eligible only until
expiry. A delivered invalid reading clears it immediately. No output
goes to a virtual or physical motor.

At revision `ea4a51e` the C observer and Python replay agreed on all
36,000 schedule decisions including abstentions. The separate fixed
neural control matched on 283,877 inputs. On the Mac, AddressSanitizer
and UndefinedBehaviorSanitizer passed 25,000 fits checked against
exact fractions (seed 80019). The unit test covers all 16 masks for
the earlier four slots and half-way rounding at both boundaries.

The original Cortex-A7 compile check with the flags above reported
a 72-byte stack frame for the fit, excluding two calls to
`__aeabi_ldivmod`. The [freestanding link check](#freestanding-arm-link)
below covers the replacement.

### Optional projection limit

`xne_fit5_bounded` applies the [experimental stop rule](evaluation.md#limiting-overshoot-results)
after the integer fit. With a nonzero `gaps_only` argument it changes
only windows with an interior missing transmission. Leading padding
does not count. A zero argument applies the check at every decision.
The original `xne_fit5` interface and defaults are unchanged.

The C replay and Python agreed on all three variants at 112,000
deadlines, including abstentions. A separate run with address and
undefined behavior sanitizers and seed 80019 matched 25,000 exact
rational test cases per limited variant. The Cortex-A7 compile check
reported 40 bytes of wrapper stack in addition to the existing fit
and division helper. No target execution or lens commands were involved.

### Optional turn fit

`xne_fit5_turn` starts with the limited forecast and refits from the
observed pivot only when two or more successive changes support the
opposite direction. The 16-unit minimum scales with the separation
between readings. Missing slots keep their time offsets. The clipping
mask uses bit zero for the newest slot. A flag on any valid input
retains the limited line. A zero mask disables that check. See the
[turn comparison](evaluation.md#turn-results).

The C and Python predictors agreed across 232,000 deadlines for each
of the five fit modes. A separate 25,000-case host sanitizer run
(seed 80019) included 1,910 refits checked against exact fractions.
The Cortex-A7 compile check reported a 56-byte wrapper frame in
addition to called functions. No hardware resource or timing claim
follows from this check.

### Freestanding ARM link

The [link check](../tools/check_arm_link.py) compiles the five-slot fit,
contrast fit, paired-view matcher, predictive controller, FocusNet
kernel, observer and selector for the Cortex-A7 test
profile. It links all functions with no startup code or support libraries
and rejects undefined symbols. The temporary ELF has no runnable entry
point. The linker uses its own default layout. No X-H1 memory map,
startup configuration or firmware is involved.

On a Mac with Clang and the project's existing Rust LLVM tools, point
`--llvm-bin` at the directory containing `rust-lld`, `llvm-size` and
`llvm-nm`. For example, with the pinned toolchain installed locally,

```sh
bin="$HOME/.rustup/toolchains/nightly-2026-10-10-aarch64-apple-darwin/lib/rustlib/aarch64-apple-darwin/bin"
.venv/bin/python -m tools.check_arm_link --llvm-bin "$bin"
.venv/bin/python -m unittest discover -s tests -p test_xh1_delivery.py -k test_native_and_exact_rational_fit -v
```

With the GNU `arm-linux-gnueabihf` cross tools use
`python -m tools.check_arm_link`. The [ARM workflow](../.github/workflows/arm.yml)
also runs the C test drivers under QEMU. That workflow was updated
locally. Only the Clang/LLD cross-link and native Mac tests were run
for this result.

At `c0d79ab` the link failed on two calls to `__aeabi_ldivmod`.
At `d587230`, Apple clang 21 and LLD 23.1.3 produced a link with no
undefined symbols. It contained 5,716 bytes of code, 66 bytes of
read-only constants and 32 bytes of ARM unwind metadata. This excludes
trained weights, live state and any integration code. Fit object code
grew from 2,136 to 2,164 bytes. Its compiler-reported stack frame grew
from 72 to 76 bytes. The bounded and turn wrappers used 40 and 56
bytes respectively, each excluding callees. These figures establish
neither a usable camera ABI nor available memory.

The fit now rounds the absolute projection before reflection. Integer
translation by 4096 and reflection preserve half-to-even rounding.
Only the lowest 12 quotient bits and the exact remainder are needed.
Rounding 4095 up to 4096 therefore gives position zero. Hosted builds
use integer division. Freestanding builds use shifts and subtraction.
With at most five slots, the denominator is at most 750 times the
largest 32-bit unsigned value. The absolute numerator is bounded by
3,072,000 times that value, below 2⁵⁴. The divisor only doubles while
it is at most half the numerator, so the shifts stay within range.

The two native builds agreed with an exact fraction reference on
108,192 cases under address and undefined behavior sanitizers. These
included 8,192 positive and negative half ties covering a full period
in both directions and 100,000 generated cases across all availability
masks (seed 157000). Checks included bounded and turn forecasts with
3,142 pivot refits. Local input SHA-256 was
`918750f2d6bab9cc806c7b2ffdacb3b318faca4cdc18ceea91659705aa8b60f4`.

On the M2, Darwin 27.2.0 arm64, a separate native check used 4,096
synthetic tracks (seed 157001), a period of 800,000 and alternating
horizons of 3,134,119 and 3,747,744. Median batch averages across
20 batches of 262,144 calls were 12.85 ns for the prior fit, 8.89 ns
for the new hosted fit and 18.03 ns for the freestanding arithmetic.
Every batch summed to 267470208. The freestanding calculation costs
more on this host. These timings cover native Mac code only.

### ARM execution check

At `b9a1fc8`, the [self-test](../tests/arm_pipeline.c) ran in a separate
Unicorn process using its default Cortex-A7 model in ARM mode. Only
XNE code and synthetic inputs ran. This profile makes no claim about
the X-H1's CPU configuration, memory layout or deadlines.

Apple clang 21 initially emitted a word store at offset 18 into the
result of `xne_poll`. The emulator stopped on that instruction. Adding
`-mno-unaligned-access` to the freestanding build fixed the exception
with the CPU settings unchanged. Runtime code grew from 5,716 to 5,720
bytes, excluding the test and model.

The [generator](../tests/test_fixed.py) uses seed 158000 for 512 histories.
Each run compared the plain and turn fits, raw FocusNet and motion
correction with Python. Both the turn fit and corrected model passed
through the selector across a 32-bit clock boundary. Per run, 1,024
ready proposals were accepted and 7,168 guest positions were retained
on deadline completion, stalls, failures, expiry, abort, low confidence
or excessive displacement. All duplicate requests returned no decision.
These checks establish agreement and fallback behavior only.

| Weights | Emulated instructions including tests | Largest observed stack depth |
|---|---:|---:|
| Random fixture, seed 123 | 7,547,675 | 304 bytes |
| Local trained checkpoint | 7,549,135 | 304 bytes |

The stack depth includes the test callers and covers only these paths.
Corrupting the expected fit on row seven returned `0x701`. Stopping
after 100 instructions produced a successful emulator status but failed
the return checks. Both controls were repeated with the committed build.

Run the automated test locally or with the ARM workflow's compiler and
QEMU settings. To reproduce the separate bare ARM build on the Mac, use
the LLVM directory above and an empty local output directory.

```sh
.venv/bin/python -m unittest discover -s tests -p test_fixed.py -k pipeline -v
p=artifacts/arm-check
mkdir -p "$p"
PYTHONPATH=tests .venv/bin/python -c 'from test_fixed import fixture, pipeline_headers, quantize
from pathlib import Path
pipeline_headers(Path("artifacts/arm-check"), quantize(fixture()))'
.venv/bin/python -m tools.check_arm_link --llvm-bin "$bin" --pipeline-dir "$p"
"$bin/llvm-nm" "$p/pipeline.elf" | grep ' xne_test$'
"$bin/llvm-objcopy" -O binary "$p/pipeline.elf" "$p/pipeline.bin"
```

The local runner used Unicorn revision `a98625a8`. It loaded the flat
image at the start of text (`0x10000`, read/execute), entered `xne_test`
and set SP to the top of one 4 KiB read/write page at `0x201000`.
LR pointed to the stop address `0x300000`. Limits were five seconds
and 20 million instructions. Require a clean stop at that address,
restored SP and R0 equal to `0x584e0200`. The runner and weights stay
local. For the trained run the generated weights header had SHA-256
`dd56a656030e4e1867e435197a9fdf01d375ddded676d6875da8a9d1b33d9968`.

### Contrast scans on ARM

At `938b111` the [ARM test](../tests/arm_pipeline.c) also replayed
the [20 archived virtual requests](../evidence/xh1-af-observer.json)
with [their timing](../evidence/xh1-af-observer-timing.csv). The build
commands above now generate `scans.h` alongside the synthetic cases. The
[C fit](../runtime/peak.c) receives paired positions and contrast scores,
including any later endpoint scores. Python supplies the comparison
answer separately. The guest destination enters at selection. The test
image excludes target truth and firmware.

The fit requires increasing positions, a unique interior maximum and
at least two further positive endpoint readings. The full endpoint
spread must be at most 10% of the maximum. The caller must still
validate frame pairing, availability and continuity. These conditions
come from the virtual fixture.

| Recorded run | Guest | C peak | Selected virtual position |
|---|---:|---:|---:|
| move_1, second request | 1278 | 1434 | 1434 |
| occluded_1, second request | 1278 | 1434 | 1434 |
| delayed-move, second request | 1014 | 1455 | 1014 |

The other 17 fits abstained. All 180 [fault cases](#replay-checks)
kept the guest position. Changing the expected peak in row four to
1435 triggered the replay failure code `0x80000001`. Times here are
replayed event labels. The stall case withholds completion. It does
not interrupt a stalled selector or exercise a hardware watchdog.

On the same Mac and ARM profile, adding the fit brought runtime code
to 6,256 bytes (+536), with a 32-byte compiler-reported fit frame.
Counting emulated instructions from function entry through return gave
9–105 for abstentions and 336, 336 and 339 for the three accepted fits.
The selector took 87–127 instructions under normal replay and 76–97
with faults. The largest observed stack depth was 424 bytes including
the expanded self-test. These observations exclude sensor acquisition
and scheduling and cannot establish camera latency.

Both C and Python now round integer scans to nearest even using exact
arithmetic. The previous float calculation rounded 3.5 down to 3 and
10.5 up to 11 on two [uneven scans](../tests/test_observe_focus.py).
The native C and Python fits agreed on 50,000 generated scans (seed
159000, 25,054 accepted) and on all 6,020 [archive and noise cases](evaluation.md#results-on-archived-virtual-scans).
Running `python -m tools.compare_xh1_observer` gave identical output
before and after the rounding fix. The blind reversal still increases
error. These are repeat observations of a small set of virtual scenes.

### Guest fallback in offline replay

The [selector](../runtime/selection.h) compares the recorded guest
position with one independently computed estimate. It runs only in
the host replay. Neither FujiMod nor a physical lens receives its output.

Use a single serialized owner and an independent sequence of scheduled
guest requests. Assign each job its request ID before computation.
Never derive the expected ID from the worker's last answer. Drain old
work before resetting for another run. The saved move, reversal and
occlusion runs share request tick 3025107416 and guest position 1278,
yet the reversal has no eligible fit.

Call `xne_select` even when no frame or completion arrives. The owner
must supply both the scheduled tick and its actual handling time. The
simulated scheduler can call exactly on tick. A late owner keeps the
guest position. An early call returns no decision and leaves the request
open. Only a matching, fresh result with the last observer event strictly
before the scheduled tick can change the position. A decision closes
the request, so late results cannot reopen it. Repeats, zero IDs and
invalid guest positions yield no position. A later valid request can
recover from a transient failure. Abort and clock reversal disable
substitutions until reset.

#### Replay checks

Run from the repository root with a C99 compiler.

```sh
python -m unittest discover -s tests -p test_selection.py -v
```

At `fda47a2`, the [tests](../tests/test_selection.py) replayed 20
[recorded requests](../evidence/xh1-af-observer.json) with their
[timing](../evidence/xh1-af-observer-timing.csv). The experiment used
the contrast-checked fit, a permissive nine-period age limit, threshold
3072 out of 4096, one period between changes and a maximum difference
of 256 virtual units from the guest. One virtual unit equals two Q12
counts. These are test settings. They do not limit physical speed or
establish acceptable lens travel.

- Two of three eligible fits changed the simulated destination to 1434.
  The third differed from the guest by 441 units and was rejected.
  The other 17 requests had no fit.
- All 180 fault cases retained the original position and the corresponding
  simulated approach. The nine variants covered lost input, low confidence,
  stalled work, expiry at eight periods, worker error, a completion at the
  request tick, a later completion, late handling and manual abort.
  Only two cases per variant could otherwise have changed the destination.
- On the moving example the error fell from 130 to 26 virtual units.
  Changing only the unseen target to 1024 raised error from 254 to 410.
  Timeliness cannot establish prediction quality.

An additional local stress run used seed 149000, Darwin 27.2.0 arm64,
Python 3.13.7 and Apple clang 21 with address and undefined behavior
sanitizers. A separate schedule calculation matched 45,670 guest
choices and 4,330 changes. All 12,500 duplicates yielded no decision.
The input event log SHA-256 was
`93be6f53ab1fb113f139c6c815e809aa5e0d19231bd4422a81f3b87a1112eea5`.
A pipe test withheld completion until the guest answer was received,
then verified rejection of the duplicate and acceptance on a fresh job.
The Cortex-A7 compile check above produced 476 code bytes and 16 unwind
bytes for the selector, with a 72-byte stack frame for selection excluding
callees. It still requires the observer object.

This does not protect against a stalled owner, an incorrect request ID
from the owner, a blocked guest path or a move already in progress. The
exact-tick policy is specific to the replay. An independently scheduled
watchdog, measured target deadlines, emulator integration and recovery
on X-H1 2.15 remain open.

### Isolating the contrast fit

Keep the final selector on the guest side. In the archived runs the
guest position first appears at the request tick. Sending that position
to another process earlier would leak future information into a replay.

The [POSIX worker](../tools/xh1_preview_worker.py) computes the existing
contrast-checked fit from a token and chart samples. The replay owner
keeps the guest position and the clock. It sends at most one local
datagram per job and samples the reply once using nonblocking I/O.
Missing the sample closes the job. Until the old reply can be discarded,
new work is skipped so a stall cannot build a queue. Tokens must increase
across runs sharing a worker. A dead process requires replacement outside
the timed path. Startup and cleanup may block.

Run the [regression tests](../tests/test_selection.py) on macOS from
the repository root with a C99 compiler.

```sh
python -m unittest discover -s tests -p test_selection.py -v
```

At `f1d66be` the test stopped the fit process with SIGSTOP, verified
the stop, queued an otherwise usable fit, then replayed all 20 requests
through the C selector before continuing the process. All 20 kept the
guest position. The late answer was discarded. Staging ready replies
again restored both eligible changes. Aborting with ready replies and
terminating the worker each kept all 20 guest positions. The sequence
passed 20 repeat runs. The ready controls wait outside simulated time.
The C replay consumes recorded events and does not run camera firmware.

#### Mac timing checks

On Darwin 27.2.0 arm64, Python 3.13.7, a local check sampled the 20
recorded inputs with replacement using seed 150000. After 100 warmups,
1,000 ready jobs took a median 15.0 µs and p95 17.0 µs from submission
through receipt, including a harness wait for the positive control.
During 1,000 attempts with the worker stopped, only one job entered the
socket. Submission and immediate sampling took a median 0.96 µs, p95
1.04 µs and observed maximum 12.13 µs. There were no substitutions
available. The first 1,000 jobs after resuming all received replies.
After termination, 1,000 attempts returned no estimates. These checks
exclude the C selector, camera input and any actual guest scheduling.

A separate experiment moved the selector itself into a process compiled
with Apple clang 21 at `-O2`. It alternated the two eligible requests,
preloaded the observations, then sent the guest position at the request
and made one immediate nonblocking read. No answer was available in
200 attempts with a stopped selector or 200 with a running selector.
All later replies proposed 1434 in place of 1278. The harness drained
them after the decision. Adding a wait here would delay the guest.
No host time has been converted into camera ticks.

This isolates a stalled fit in a host fixture. A stall of the guest
path itself, a hardware watchdog and device rollback remain untested.

### Recovery after a stalled focus estimate

The first scan in each archived pair had no usable fit. The original
stall test therefore started no job on those scans. At `b5a8de7`,
[the ARM test](../tests/arm_pipeline.c) injects a pending first job
before each of requests 4 and 8. Its synthetic late answer of 2304 Q12
passes both distance limits. The next fit uses the archived readings.
Each pair shares one selector with no reset between requests.

Before the fix the selector kept the guest position, but a late answer
could reappear as ready in an observer poll. Closing a request now
retires pending or ready work through its ID. The test returned
`0x80000004` with the old selector and passed with the fix.

| First job completes | Second request, both fit methods |
|---|---|
| Just after closure, before the next offer | Fresh estimate |
| Just before the new job finishes | Fresh estimate |
| One tick before the next deadline | Fresh estimate |
| Exactly at the next deadline | Guest position |
| After manual abort | Guest position |

Across 20 pairs, all first decisions retained the guest position.
The 12 recoveries used 2868 Q12 for the checked fit or 2816 for the
Gaussian fit. The eight deadline and abort controls kept 2556.
These are archived virtual requests with injected worker timing.
The guest did not run again or respond to an interrupted move.

The [Cortex-A7 fixture](#arm-execution-check) returned `0x584e0200`
after 7,849,560 instructions with 432 bytes of observed stack depth
including callers. Image SHA-256 was
`473762cc40066df344832a61a2843d5f491de8df7d2ebaffbf080d04ec64d641`.
The changed requests took 143 selector instructions, up from 127.
Repeating the [interruption sweep](#interrupting-the-arm-selector)
for both requests and both fits kept the guest position at all 572
stops before return, including instructions 141 and 142 where the
proposal was already visible. Budgets of 143 and 144 accepted all
eight completed returns. Camera timing remains unknown.

### Interrupting the ARM selector

At `a166abb` the [replay watchdog](../tools/xh1_watchdog.py) held the
guest position outside the emulated CPU. At the end of a simulated
instruction budget it sampled a private local datagram socket once
without waiting. It checked the request ID, emulator status, instruction
count, return address and stack restoration before using the result.
It also enforced the original position and spacing limits. Missing,
late or invalid results kept the guest request and disabled changes
for the rest of the run. Restart used a new CPU, channel and owner.

The Mac test used Apple clang 21, Darwin 27.2.0 arm64, Python 3.13.7
and the [Cortex-A7 build above](#arm-execution-check). The fixture image
SHA-256 was `42875171ece6def53fec6d69c08bfe483d33be226b85544b93c75cb7bd16e89d`.
The local Unicorn adapter entered `xne_test_scans` from a fresh image
for each trial and ran up to the chosen call of `xne_select`. It saved
LR, SP and the hidden result pointer in R0, filled the result with ones
and counted instructions through the return, including callees. A zero
budget stopped before entry. The adapter invalidated translated blocks
before changing stop addresses. Without this step an initial control
ran past the second return address and exhausted its 512 instructions.

All 20 normal requests matched the archived choices. Rows four and eight
each changed 1278 to 1434 virtual units after 127 instructions. Both
produced the same [stop records](../evidence/xne-arm-selector-stops.csv)
after removing request IDs. Positions in the table use Q12. The addresses
belong only to the synthetic XNE test. Two complete sweeps agreed.

| Selector budget | Result in emulated memory | Watchdog output |
|---|---|---|
| 0–124 | Incomplete | 2556 |
| 125–126 | Proposal 2868, function still running | 2556 |
| 127–128 | Proposal 2868, returned with restored stack | 2868 |

In two more trials the adapter suspended itself with SIGSTOP after
instruction 126. The parent confirmed suspension and selected 2556
before resuming the child. The late 2868 never reopened the request.
Fresh runs retained the reversal control and restored both eligible
changes. Run the recorded regression without Unicorn using
`python -m unittest discover -s tests -p test_watchdog.py -v`.

The harness staged completed stop records before sampling for the
budget sweep. It supplies a simulated slice between request and
decision. The separate suspension test checked silence during that
slice. Neither establishes enough time to schedule this work on the
camera. The owner, its clock and the emulator supervisor must remain
independent and responsive. No physical or firmware handoff was tested.

### Verifying a completed ARM result

A normal return can contain a wrong position. In the old watchdog
(`16e9e21`), flipping bit 9 of 2868 gave 2356. Both positions were
within the allowed 512 Q12 counts of the guest's 2556. The change
reversed direction and still passed the return and timing checks.

At `81eb6ef` the independent Mac owner runs `verify_scan` once per
request using its own copy of the [scan readings](../evidence/xh1-af-observer.json)
and [timing](../evidence/xh1-af-observer-timing.csv). The Python fit uses
exact fractions. The ARM fit uses integer arithmetic. Neither sees the
target position. The owner stages the answer before sampling the
supervisor socket. For this replay the check completes at the simulated
decision tick. That timing is assumed.

A substitution needs an exact match to a fresh, confident result for
the same token. The owner still enforces the movement and spacing
limits. A newer scan clears the prior check even if the new input is
unusable. Missing or contradictory evidence on a proposed change
keeps the original guest position and disables changes for the run.
A matching guest return needs no fit. Early polls bind the deadline,
guest and instruction budget. Duplicate polls still advance the clock
so they cannot conceal a time reversal.

The local Unicorn adapter ran the same XNE-only Cortex-A7 fixture
as the interruption test above. For each of 20 requests it saved the
[normal return](../evidence/xne-arm-selector-returns.csv), then repeated
the run with isolated changes to the returned choice in emulated memory.
Each run had an independent owner and a 512-instruction selector budget.
The token, status, instruction count, PC and stack checks were intact.

| Returned choice | Attempts | Changes accepted before | Changes accepted after |
|---|---:|---:|---:|
| Unmodified | 20 | 2 | 2 |
| One bit flipped in the 16-bit position | 320 | 20 | 0 |
| Proposal of 2868 regardless of scene | 20 | 4 | 2 |
| Proposal two counts above guest | 20 | 20 | 0 |

Only moving and occluded rows 4 and 8 supported 2868. Row 6 had
the same guest position and request tick but showed a reversal.
The other independent fit on row 18 exceeded the movement limit.
A separate sweep of all 4,097 Q12 positions across the 20 recorded
returns allowed just those two changes. Both process suspensions and
all 254 interruptions still kept the guest position. Two ARM runs
agreed on all 380 records. Local CSV SHA-256 was
`5ffb980a3899999ad856a715dd10351474878bb8eed05012ef0010528c96c345`.

Reproduce the comparison from recorded returns without Unicorn using
`python -m unittest discover -s tests -p test_watchdog.py -v`. The
test applies the same changes to the records. All 251 host tests
passed, and both 40-episode seed 42 benchmarks matched prior outputs.

On the M2 with Darwin 27.2.0 arm64 and Python 3.13.7, a local timing
check sampled 4,000 normal requests with replacement after 100 warmups
(seed 192000). Median and p95 times were 2.17 and 7.04 µs to check
the scan and 1.13 and 1.38 µs to sample a staged reply. These times
exclude the ARM work and input delivery. The owner needs independent
execution time and trusted inputs. Agreement cannot detect a shared
sensor error or motion after the final observation. This replay covers
an uncommitted request only. It does not undo a move already in flight
or establish an X-H1 watchdog, timing budget or recovery path.

### Interrupting a virtual lens move

At `e663b4b` the [host replay](../tools/check_xh1_interrupt.py) ran the
recorded ARM returns through the independent watchdog. Only requests
4 and 8 changed the destination. Both simulated moves start at 2048
and head toward 1434. The recorded guest wanted 1278. The 18 unchanged
guest moves continued normally on abort.

The independent owner latches abort. Until the next poll the lens
continues along the old path. At detection, the model brakes from the
current velocity with constant deceleration and holds at rest. With
signed velocity `v` and acceleration limit `a`, stopping takes
`abs(v)/a` periods and adds signed displacement `v*abs(v)/(2*a)`.
A late poll can find the lens already stationary. The dwell starts
when motion stops. Repeated aborts do not restart braking.

**Stopping does not restore the old destination.** Every stop left
at least 156 virtual units to the guest target. The model holds
indefinitely until a new, on-time guest request after settling. No
command received during braking or dwell is queued. The new approach
starts at the actual stop position with zero speed. XNE remains disabled.

The [results](../evidence/xh1-af-interruption.csv) cover 129 equally
spaced fault times from launch to arrival, two detection delays,
three profiles and both substitutions. These 1,548 cases repeat the
same geometry on two different scans. Durations below are frame
periods since the fault. Each column gives a separate sampled maximum.

| Profile | Poll delay | Extra travel | Time to rest | Ready for guest | Guest arrival |
|---|---:|---:|---:|---:|---:|
| Ramp | 0 | 90.90 | 0.711 | 0.711 | 4.311 |
| Ramp | 0.25 | 154.53 | 0.961 | 0.961 | 4.561 |
| Pause | 0 | 90.90 | 0.711 | 0.961 | 4.561 |
| Pause | 0.25 | 154.53 | 0.961 | 1.211 | 4.811 |
| Slow | 0 | 115.13 | 1.131 | 1.631 | 5.921 |
| Slow | 0.25 | 165.83 | 1.381 | 1.881 | 6.171 |

The last column assumes a **synthetic** fresh request for 1278, one
tick after rounding the ready time up to the next tick. The archived
uninterrupted runs actually requested 2048 next, as detailed below.
For any phase of this cubic approach,
a conservative travel bound is `V*delay + V²/(2*a)` using the peak
speed `V = 1.5*614/duration`. At a quarter-period delay this gives
154.87 units for ramp and pause and 166.03 for slow, rounded up.
These are simulated limits. Actual position feedback, detection
latency, continued guest scheduling, motor response and safe physical
limits are unknown. This test covers a single approach from rest.
It does not establish recovery of the X-H1 or its firmware.

An independent high-precision calculation agreed on travel, stop time,
position and readiness to within 1e−10 in every case. Local per-case CSV
SHA-256 was `ecf86586ef47a47bc19cb719cd38aba0c4601cef74d2b1ff44a2a6cb0b2d68ab`.
Another 25,000 random approaches (seed 193000) checked braking and
restarting in both directions. Near the lower limit the old cubic
calculation could round position to zero while velocity was nonzero.
Evaluating the second half from the endpoint retained the remaining
distance on 990 end-of-travel checks.

Reproduce on a POSIX host with the archived XNE results and no camera.

```sh
python -m tools.check_xh1_interrupt > artifacts/interrupt.csv
cmp artifacts/interrupt.csv evidence/xh1-af-interruption.csv
python -m unittest discover -s tests -p test_xh1_interrupt.py -v
```

On Darwin 27.2.0 arm64 with Python 3.13.7, NumPy 2.5.5 and PyTorch
2.15.0, all 258 tests passed. Both 40-episode seed 42 benchmarks
matched prior outputs. The 24,000-trial [travel comparison](evaluation.md#travel-changes-the-ranking)
also reproduced byte for byte after the change to the cubic.

### Interrupting tracking

The earlier contrast summary ended at the last paired observation.
The full archived runs contain [later guest drives](../evidence/xh1-af-next.csv).
For move, reverse and occlusion, the last three 0x56 requests matched
the logged virtual travel starts and the [destination sequences](../evidence/xh1-af-rescan.json).
In the moving and occluded runs, the guest requested 1278 at tick
3025107416, 2048 at 3029827094 and 1022 after release at 3037926540.
That leaves 5.8995975 frame periods between the first two requests.
The reversal control had no approved substitution.

These times come from **uninterrupted** X-H1 2.15 emulator runs.
The [host replay](../tools/check_xh1_tail.py) uses them as a fixed
schedule. The firmware has never seen these simulated interruptions.
It could change its timing or its next destination in response.

At `f5f7ace`, queue a synthetic tracking rate of ±64 units per period
after each approved approach to 1434. A timestamped observation must
arrive before restart and be less than one period old. The timestamps,
rates, expiry and braking profiles are test assumptions. No subject
position or future request timing goes into the tracking plan.

#### Missing feedback checks

For the [stalled poller comparison](../evidence/xh1-af-tail-window.csv),
stop polling at restart until the next recorded guest request. The
initial observation was captured 0.25 periods before restart and
arrived 0.125 periods before it. The longer control permits three
periods of travel at the requested rate including acceleration, then
decelerates. The limited variant plans both ramps and settling within
the remaining 0.75 periods of fresh feedback. Its peak speed cannot
exceed half the available motion time times the acceleration limit.
Later updates cannot extend a programmed move.

| Profile | Longer control travel by next request | Limited travel | Time to settle with limit |
|---|---:|---:|---:|
| Ramp | 141.49 | 36.62 | 0.75 |
| Pause | 125.49 | 20.62 | 0.75 |
| Slow | 44.66 | 2.81 | 0.75 |

Across two schedules, two directions and three profiles the longer
control was still moving in all 12 cases. It braked and discarded the
busy request. The limited move accepted all 12 requests at their
recorded ticks. All 72 missing, late or stale launch controls stayed
at 1434 until the next guest request. The limited move is the default
for this offline interruption fixture only. Its short travel could
hurt tracking. No improvement in focus quality is established.

#### Interruptions throughout a longer tracking move

The [separate stress sweep](../evidence/xh1-af-tail-stop.csv) keeps
the longer control to exercise acceleration, cruise and deceleration.
Synthetic feedback arrives every half period with an eighth-period
delay until the fault. Abort at 129 equally spaced times from restart
to rest, with detection delays of zero or a quarter period. Cancel
any queued restart, preserve elapsed dwell and brake once. A move
already braking retains its scheduled endpoint. Stop calculations
allow only floating-point roundoff at the travel limits.

Maximum travel after a fault increased from 5.69 to 21.69 units on
ramp and pause and from 11.38 to 27.38 on slow with delayed detection.
The longest time to rest was 0.606 periods. Of 3,096 cases, 1,536
detections were after the next recorded request and were scored for
motion only. Of the remaining 1,560 cases, 1,168 accepted the next
request. The other 392 were braking or settling, discarded the request
and accepted the later post-release command. An aborted controller
stayed disabled throughout.

Independent rational arithmetic reproduced the stop positions,
distances and times within 1e−10. The local case CSV SHA-256 was
`897353b1639dd22e25f104d690a124301d0f55bf841d2cab56b77afe3667566e`.
Another 297,216 samples checked tracking near either end stop and
25,000 randomized cases checked the feedback window (seed 194000).
Reproduce with Python 3.13.7 on a POSIX host.

```sh
python -m tools.check_xh1_tail > artifacts/tail-stop.csv
cmp artifacts/tail-stop.csv evidence/xh1-af-tail-stop.csv
python -m tools.check_xh1_tail --windows > artifacts/tail-window.csv
cmp artifacts/tail-window.csv evidence/xh1-af-tail-window.csv
```

On Darwin 27.2.0 arm64, all 264 tests passed. Both reports, the
previous 1,548 approach interruptions and the 24,000-trial travel
comparison reproduced byte for byte. Both 40-episode seed 42
benchmarks matched prior results with NumPy 2.5.5 and PyTorch 2.15.0.

### Gaussian peak on ARM

Commit `033729c` adds an experimental fit for the eight-pixel Gaussian
grating. The original fit remains the default. For this model the
logarithm of the contrast is a quadratic in position. The [C observer](../runtime/peak.c)
uses repeated squaring for 12 fractional bits of log base two, then
interpolates the three values around the maximum. Four to seven positive
samples, a unique peak and the existing stable endpoint are required.

For every sample at distance d from the rounded estimate, add back
the calibrated loss in log units. The coefficient is π²/(2 × 1024²
× ln 2), rounded to 7290 in Q30. Reject a spread above 622 Q12 units
(approximately a 10% drop). This requires consistent shape across
the scan. A moving or unrelated scene can still pass it. The Mac
watchdog recomputes the answer using Python's log2 and rational
interpolation, and requires exact agreement with the selected position.
Disagreement retains the original guest request.

Rebuild the [ARM test](#arm-execution-check) with current headers.
The standard entry exercises both fits. The isolated
`xne_test_gaussian` entry replays just the new fit and selector.
On the local Cortex-A7 Unicorn test with seed 123 fixture weights,
the full pipeline returned 0x584e0200 after 7,730,719 emulated
instructions, restored SP and reached 368 bytes of observed stack
depth including the test callers. The flat XNE test image SHA-256
was `fe67948d347b34a70226de1a6f27eccf3ea27a81194f375b46798debd5649309`.

The [20 new return records](../evidence/xne-arm-gaussian-returns.csv)
came from the local supervisor at the selector boundary. Only tokens
4 and 8 changed position, both to 2816 in Q12 (1408 virtual units).
All nine fault scenarios kept the guest destination on every request.
The separate Mac tests rejected every single-bit position corruption
and cross-swapped proposals. Native C and Python agreed on 6,020
archived and perturbed inputs, 50,000 random scans and 50,000 synthetic
Gaussian scans with up to 5% independent uniform perturbations
(seeds 159000 and 224000 respectively). This is sampled agreement.

For tokens 4 and 8 the original fit took 333 emulated instructions
and the log fit took 1,329. The latter needed 1,338 to reject the
delayed disc candidate. The 512-instruction budget covers only
selection, which took 127 instructions on the changed requests.
These counts give no physical timing guarantee. See the
[paired approach results](evaluation.md#centering-results).

### Paired views on ARM

At `7c739b3`, the [integer matcher](../runtime/phase.c) estimates signed
virtual focus error from one, two or six synthetic pairs. Each pair
uses 6,144 bytes of caller storage. Six require 36,864 bytes. The
matcher streams rows and keeps no state between calls. The host checks
exposure continuity and corroborates the live signal before the
six-frame retry. Target identity and freshness remain the caller's
responsibility. The matcher cannot request a lens move.

For each half, the matcher centers horizontal differences by column,
correlates 17 shifts, then refines a unique interior peak. Scores
use units of 10⁻⁸ so that the inclusive 0.12 margin is representable.
The initial binary rounding rejected one exact margin case. Increasing
shift precision from 20 to 24 fractional bits also fixed two one-unit
errors in the generated sweep. The conversion of 99/10240 pixels per
unit comes from the simulated pupil geometry.

Run `python -m unittest discover -s tests -p test_phase.py -v` for
the [C self-test](../tests/arm_phase.c) and Python comparison. NumPy
and Pillow enable the noisy cases. For the isolated ARM test,
[generate](../tests/test_phase.py) `phase_cases.h` with
`write_cases(folder, [*vectors(), *noisy_vectors()])`. Link the
self-test first with `runtime/phase.c`, using entry `xne_test_phase`
in the synthetic [ARM setup](#arm-execution-check).

Apple clang 21 at `-O2 -ffreestanding -mno-unaligned-access` with
the Cortex-A7 soft-float profile produced 2,792 bytes of matcher
code without external symbols. Unicorn returned zero with the stack
restored after 14,264,429 instructions for 22 cases plus argument
checks. Maximum observed stack depth including the caller was 1,168
bytes. An interrupted run at 100 instructions failed the completion
check. Eight additional examples from low-light replay also passed.
The Mac address and undefined behavior sanitizer runs passed.

The Mac C build agreed with Python on 5,811 signed estimates and
3,981 rejections across seeds 360000–360015. Running the C matcher
in place of the centered estimate in the [faint-target experiment](../tools/check_xh1_integration.py)
preserved every report byte for byte. Missing images were rejected
by the host before calling C.

| Replay | Seed | Trials | C calls |
|---|---:|---:|---:|
| Generated | 355000 | 256 | 25,311 |
| Local noise samples | 356000 | 256 | 25,100 |
| Dropped exposures | 357000 | 256 | 17,302 |
| Public textures | 358000 | 384 | 33,069 |

This sampled agreement preserves the existing tracking failures too.
It establishes neither access to X-H1 paired views nor camera memory,
timing or focus accuracy. The replay controller still runs in Python.

### Streaming low-light observations

At `ba1a88e` the [streaming observer](../runtime/phase.h) takes one
settled synthetic pair at a time. It tries ordinary matching, then
four-row pooling, then a strict check with the previous rejection.
The last check can span a change in exposure. The six-frame retry
requires five consecutive rejections at the same exposure, subject
and settled lens position. The caller must identify the subject,
advance the pose ID after any move and initialize a new session before
frame numbers wrap. Gaps and invalid inputs break the history.

Before retrying, the observer compares the latest left-minus-right
signal with the five older pairs. It subtracts column means for each
half independently and applies a separable 1, 2, 1 filter only to the
older data. Both correlations must round positive and their mean must
exceed 0.10. Scores near a rounding boundary can differ from Python.
Combined estimates within 64 virtual units are suppressed. A combined
result never contributes to velocity.

In the [latest-frame challenge](../tests/test_xh1_faint.py) using
seeds 359000–359015, the Mac C check agreed with Python on all 2,560
windows. It rejected all 2,048 blank, reversed, refocused or shifted
last frames. It also discarded 255 of 318 otherwise eligible corrections
on unchanged scenes. This tradeoff limits recovery in low light.

In the four replays above, the Mac C observer supplied the six-frame
method's inputs to the Python controller. The strict control stayed
in Python. Signed error, number of pairs used and rejection history
length matched Python at all 26,284 observations. There were 12,012
single-pair estimates, 28 two-pair estimates, 144 six-pair estimates
and 14,100 abstentions. The four reports were unchanged, including
the reversal losses. No six-frame retry succeeded with regular drops.

For the [ARM stream test](../tests/arm_phase_stream.c), generate
`stream.h` with `write_stream(folder)` from [test_phase.py](../tests/test_phase.py).
Use the same soft-float build as above with entry `xne_test_stream`
and 48 KiB of synthetic stack. The test reuses one input buffer and
wraps the history before the final reading. Reversing just the lower
half, skipping a frame or changing subject, pose or exposure prevented
the six-frame result. Interrupted runs at 100 instructions failed the
completion check. Address and undefined behavior sanitizers passed on
the Mac. Run the host cases with
`python -m unittest discover -s tests -p test_phase.py -v`.

For a 44-pixel row the absolute dot product is bounded by 44 × 6120²,
which fits a signed 32-bit integer. Updating 64-bit totals once per
row per shift reduced the Unicorn test from 62,860,895 to 41,279,787
instructions. These are counts for the same test with different
accumulation orders. They provide no physical timing guarantee.

| Sampled call | Original loop | Row accumulation |
|---|---:|---:|
| One pair | 789,668 | 460,541 |
| Two pairs | 985,045 | 600,335 |
| Six pairs | 1,544,756 | 1,101,943 |

The optimized ARM phase object used 4,648 bytes of code. The tracker
occupied 30,744 bytes including the five saved pairs. The input needed
6,144 bytes. The test placed both on its stack and reached 38,208
bytes including 1,240 bytes below the caller. The full freestanding
link passed without runtime helpers. Fine correction and forecasting
still run on the host. Subject identity, signal availability, execution
deadlines, memory headroom and safe recovery remain unverified on the X-H1.

### Predictive tracking on ARM

At `28cc547`, the [C controller](../runtime/pursuit.c) closes the
focus loop in the settled six-frame experiment. Each proposal drives
the virtual lens, which changes the next simulated exposure. The host
still owns exposure timing, trajectory simulation and the release
cutoff. There is no camera interface.

Run the native comparison with a host C compiler, NumPy and Pillow.
The command reports strict, six-frame Python and integer results on
the same scenes. Add `--loss` to drop one exposure in four.

```sh
.venv/bin/python -m tools.check_xh1_integration --integer --seed 355000
.venv/bin/python -m unittest discover -s tests -p test_phase.py -v
```

The fine check fits the signed brightness difference to the horizontal
gradient separately in each half. It requires two consistent readings
on consecutive frames at the same pose. On seeds 371000–371015 it
matched Python on 4,500 estimates and 1,324 rejections. The velocity
estimate uses the original target before fine correction. Combined
readings clear velocity history.

The controller represents positions in Q19 virtual units. For a target
receding faster than 16 units per period, cap speed v at 64 and project
to the launch time to obtain gap g. For the virtual acceleration of 360,
the predicted distance is g + v(v + √(v² + 360g))/180, limited to
available travel and 256 units. Simulation constants do not establish
physical lens limits.

The local Unicorn test ran the freestanding ARM build on the same
four replay sets as the streaming experiment. A local adapter compared
the returned observation count and signed proposal with native C at
each call. Only the emulated result drove the next virtual exposure.
All 26,284 calls matched and returned with the stack restored within
the test cutoff of two million instructions per call. All 576 trial
scores matched Python.

| Input | Trials | Calls | Virtual moves | Reversals |
|---|---:|---:|---:|---:|
| Generated | 128 | 5,835 | 209 | 29 |
| Local noise samples | 128 | 5,789 | 239 | 29 |
| Dropped exposures | 128 | 5,906 | 171 | 20 |
| Public textures | 192 | 8,754 | 324 | 43 |

On 256 additional native runs at normal and low gain, seeds
373000–373015, all 560 moves matched Python in launch time and
direction. Endpoint differences stayed below 0.000007 virtual units.
The [faint-target limitations](evaluation.md#faint-target-results)
remain. For example, on the local noise samples the six-frame method
held 65 of 256 return frames in tolerance versus 72 for strict matching.

The [ARM self-test](../tests/arm_pursuit.c) uses the same `stream.h`
as above with entry `xne_test_pursuit`. It covers fine confirmation,
both travel directions, subject changes, missing data, travel limits and
combined readings. It returned zero after 19,512,154 instructions.
Observed stack depth including the test was 38,312 bytes, of which
1,312 were below the caller. The state occupied 30,768 bytes and the
input 6,144 bytes. Soft-float ARM code used 1,904 bytes for pursuit
and 4,648 for phase. These are sampled resource measurements. Late
results, interrupted state updates, stock fallback and recovery still
need independent checks before any consideration of deployment.

### Interrupting predictive tracking

At `84fb98f` the [host watchdog](../tools/pursuit_watchdog.py) owns
the original virtual destination. A separate process owns the entire
controller history. Only the current pair and its acquisition metadata
go to the worker. The owner accepts one complete reply for that frame
before launch. At launch it checks pose, position, absolute travel and
distance from the guest destination. Both differences are limited to
256 virtual units. The next exposure must start after settling.

A timely abstention or zero correction preserves the guest request.
If the lens stays put, the worker can keep the rejected frames needed
for a weak-signal retry. A timeout, incomplete reply or failed check
closes the channel. The owner makes its decision without waiting for
the worker and reaps it outside simulated time. The next worker starts
with empty history. Replacing it cannot rewind the frame counter, clear
a manual abort or shorten a move in progress.

Run `python -m unittest tests.test_pursuit_watchdog -v` on the Mac.
The native tests include a suspended process and the first archived
origin and destination from the move profile. The signal and timing
are synthetic. These tests do not predict the next firmware request.

The local Cortex-A7 Unicorn adapter forwarded only completed calls
that reached the return address, restored the stack and agreed with
native C. On each build, 49 instruction stops covered fine correction,
velocity history, wraparound in the five-pair buffer and a predicted
move. Twelve stops occurred after the output write, including four
with a nonzero proposal. All 49 retained the fallback. Four deadline
ties, four late decisions and four process suspensions also fell back.
Fresh workers passed all 61 recovery sequences. Four manual aborts
stayed latched. In the velocity control, retaining the old reading
projected 235.28 units. Starting fresh correctly returned 103.

### Tracking instruction budgets

The [per-trial measurements](../evidence/xne-arm-pursuit-budgets.csv)
compare builds on two generated textures (355000 and 355001), both contrast levels
and all four motion profiles from the six-frame experiment. Use the
same noise bank seeded with 355200, gain 0.125 and full frame delivery.
Each row is a closed-loop run. Timeouts hold the current virtual position.
Recovery counts a completed observation after a timeout, including an
abstention. Three original runs timed out on their last call with no
further opportunity to recover.

| Build | Instructions allowed per call | Calls | Timeouts | Moves | Missed frames |
|---|---:|---:|---:|---:|---:|
| `84fb98f` | 2,000,000 | 720 | 0 | 32 | 142 |
| `bc5f5ca` | 2,000,000 | 720 | 0 | 32 | 142 |
| `dd24dc0` | 2,000,000 | 720 | 0 | 32 | 142 |
| `84fb98f` | 1,000,000 | 738 | 14 | 21 | 183 |
| `bc5f5ca` | 1,000,000 | 720 | 0 | 32 | 142 |
| `dd24dc0` | 1,000,000 | 720 | 0 | 32 | 142 |
| `84fb98f` | 700,000 | 738 | 62 | 21 | 186 |
| `bc5f5ca` | 700,000 | 738 | 25 | 21 | 183 |
| `dd24dc0` | 700,000 | 720 | 0 | 32 | 142 |

At `bc5f5ca` the matcher summed each pooled pixel once before computing
horizontal differences and processed the correlation in groups of four.
Across the same 720 unrestricted calls, instructions fell 16.9% from
455,123,356 to 378,370,939. The largest observed call fell from
1,138,925 to 971,096. The soft-float phase object grew from 4,648 to
5,996 code bytes and observed adapter stack depth rose from 1,360 to
1,416 bytes. The controller state and input sizes were unchanged.
The four native replay reports covering 576 trials matched the previous
build byte for byte.

At `dd24dc0` the simulated Cortex-A7 used signed dual multiply-add
for adjacent samples. The scalar path remains available when the
compiler does not advertise ARM SIMD32. Both paths skip normalization
of weak competitors. The smaller power bounds the geometric mean from
below, so the skipped positive scores are at most 0.20 or 0.40 before
rounding. A distant competitor must exceed 0.23 or 0.43 to disqualify
an otherwise valid peak. The 0.03 gap exceeds the rounding error from
normalizing powers to at least 2^30, taking the integer square root
and rounding to Q29 and decimal units. Both immediate neighbors still
receive full signed scores for interpolation.

The same 720 calls used 252,296,248 instructions, down 33.3% from
`bc5f5ca`. The largest call used 683,786. Phase code grew to 6,780
bytes and observed stack depth reached 1,800 bytes. Each completed ARM
reply matched the prior native kernel. The 49 interruption checks and
576 native replay trials also passed. Reducing the cutoff to 700,000
now preserves the unrestricted decisions, including 142 missed frames.

After freezing the kernel, a second run used four fresh textures
(379000–379003) and noise seed 379200. The last 64 rows of the CSV
cover these 32 trials at two cutoffs. At both 2,000,000 and 700,000,
the same 1,434 calls completed with 68 moves, 262 missed frames and
a peak of 685,617 instructions. The two budgets produced identical
call traces. These generated trials do not measure real lens response.

These cutoffs are experimental. Successful replies were staged one
simulated tick before launch. Counts exclude the Mac owner, process
startup, IPC and cleanup. They cannot establish worst-case execution
time, available camera memory, stock AF-C fallback or hardware recovery.

### Reusing overlapping phase windows

At `26963b5` the [phase matcher](../runtime/phase.c) computes the
right-hand sum of squares once per row, then removes one sample and
adds one for each shift. Each 44-sample window shares 43 values with
its neighbor. A six-frame, four-row sum can produce a difference of
6,120. The row power and absolute dot product fit in signed 32 bits
at 44 × 6,120². The totals across rows still use 64 bits. Groups of
eight lags reuse the left sample without changing score thresholds,
peak interpolation or rounding.

The [trial records](../evidence/xne-arm-phase-windows.csv) use the
same Cortex-A7 Unicorn setup and simulated lens as the preceding
budget tests. Keep the 48 previous trials and add 32 with texture seeds
399000–399003 and noise seed 399200, after choosing the loop layout.
Use the two contrast levels, gain 0.125, all four motion profiles and
full frame delivery. The 640,000 cutoff tests a tighter budget. The
700,000 rows repeat the earlier cutoff on the fresh scenes only.

| Trials | Build | Instructions allowed | Calls | Timeouts | Moves | Reversals | Missed frames |
|---|---|---:|---:|---:|---:|---:|---:|
| All 80 | `dd24dc0` | 2,000,000 | 3,612 | 0 | 152 | 20 | 784 |
| All 80 | `26963b5` | 2,000,000 | 3,612 | 0 | 152 | 20 | 784 |
| All 80 | `dd24dc0` | 640,000 | 3,695 | 82 | 103 | 15 | 914 |
| All 80 | `26963b5` | 640,000 | 3,612 | 1 | 152 | 20 | 785 |
| Fresh 32 | `dd24dc0` | 700,000 | 1,458 | 1 | 52 | 7 | 381 |
| Fresh 32 | `26963b5` | 700,000 | 1,458 | 0 | 52 | 7 | 380 |

At 2,000,000 instructions the two builds returned the same observation
counts and proposals on every call. Total instructions fell 13.8% from
1,278,794,882 to 1,102,814,039. The observed maximum fell from 751,627
to 688,527. Phase code fell from 6,780 to 6,496 bytes and peak observed
adapter stack depth from 1,800 to 1,792 bytes. The ARM build used Apple
Clang 21 with `-O2 -mcpu=cortex-a7 -mfloat-abi=soft -mno-unaligned-access`.
The watchdog kept the fallback at all 49 repeated instruction stops.

The remaining timeout at 640,000 came on observation 20 of the occluded
trial with seed 399003 and contrast 32. Normally the tracker abstains
and keeps history. A timeout discards that history, delaying the next
256-unit proposal by one period and adding a missed frame. At 700,000
the new build preserved all unrestricted replies on the fresh trials.

**Keep the simulation budget at 700,000.** At 640,000 the new build
missed fewer frames in nine trials and more in nine. On the fresh 32
alone, misses rose from 367 to 381. Sometimes a timeout prevented a
harmful move. These counts measure a simulated compute limit and leave
the tracking errors under unrestricted execution unchanged. No physical
deadline or improvement over stock autofocus has been established.

Run `python -m unittest tests.test_phase -v` for the portable checks.
The new edge cases place an extra feature just outside or inside the
window near opposite ends of the search. Both the ARM and native tests
matched the Python reference. An additional 12,000 native comparisons
with the previous kernel (seed 398900) matched, as did all 576 native
tracking trials in the [predictive replay](#predictive-tracking-on-arm).

### Host recovery after a tracking stall

The first recovery tests missed a moving fallback. At `fa7a53c`, after
a timeout and a guest move of 256 virtual units, a replacement worker
accepted frame one even though the simulated lens was still moving.
Closing a worker also erased the expected pose after a successful move.
Since `4fd7364` the owner retains the expected destination and pose.
It measures short guest moves from the actual decision tick and rounds
the relative settling interval up to a whole tick before adding it.
This also fixes exposure overlap at large frame numbers. If a move
exceeds the model or the motion state is inconsistent, the guest keeps
its request and the tracker stops for the session.

These checks apply to the synthetic short-step profile only. The first
archived 256-to-0 drive spans 2,880,000 ticks (3.6 periods), longer than
the modeled step. The archived test ends at the first decision. It
cannot establish the next safe exposure on the guest path.

The [benchmark](../tests/bench_pursuit.py) confirms that the child is
suspended before dispatch. The owner samples the silent socket once,
retains the original position and closes the channel. Recovery runs
from dispatch through that fallback, killing and reaping the old
process, starting a new one and deciding on the first fresh pair.
The replacement must wait for a second confirmation before moving 42
units. The six-frame control then moves 211 units on the eighth faint
input (seed 5, gain 12). Each worker owns its tracking history.

Run from the repository root on POSIX with a native C compiler.
At `72f7db1` and later, both commands run a native verifier alongside
the chosen primary. The earlier measurements used only one worker.

```sh
python -m unittest tests.test_pursuit_watchdog -v
python -m tests.bench_pursuit --python
python -m tests.bench_pursuit
```

[Raw host measurements](../evidence/xne-host-pursuit-recovery.csv)
use nanoseconds, with one setup measurement per run. On an M2 Mac,
Darwin 27.2.0, Python 3.13.7 and Apple Clang 21.0.0 at `-O2`, each
configuration ran 32 trials. The table uses milliseconds and nearest
rank p95. The first column of timings includes the initial worker
launch and first decision after setup.

| Worker | Slowest initial reply | Median recovery | p95 recovery | Slowest recovery |
|---|---:|---:|---:|---:|
| Python compiling C in each child | 337.24 | 318.94 | 329.73 | 330.05 |
| Native, built once | 33.35 | 3.54 | 3.93 | 4.27 |
| Native, built and probed once | 2.56 | 3.49 | 3.61 | 3.72 |
| Two native workers, stopped sequentially | 4.18 | 5.93 | 6.45 | 6.51 |
| Two native workers, stopped together | 3.91 | 4.57 | 4.99 | 5.03 |

At `f8142f4` call `native_worker()` before starting the simulated clock.
Building the [worker](../tools/pursuit_worker.c) and checking that a
separate process rejects a featureless pair took 196 ms once. The
median fallback alone took 15.5 µs. Sending the 6,160-byte job,
receiving and validating the 12-byte reply and deciding took a median
44.1 µs for the fine correction and 27.8 µs for the final weak frame.
Across the 48 scenes above all 2,154 native decisions matched the ARM
proposals. The 49 interruption controls also retained the fallback.

Clang reported 37,040 stack bytes for the native worker's main
function, including state and the pair, plus 2,256 for the matcher.
The standalone eight-input run reported 1,671,168 bytes maximum RSS
with `/usr/bin/time -l`. The four-trial Python benchmark including setup
reported 52,510,720 bytes maximum RSS. These separate measurements
cannot be summed into a concurrent memory bound. The benchmark
includes host scheduling and socket transfers with inputs already
prepared. It excludes exposure generation, the time deliberately spent
suspended and any real camera I/O. It stages replies on a simulated
clock and establishes neither worst-case latency nor a target deadline.

### Checking completed tracking replies

At `824b175`, the host accepted 169 of 768 corrupt replies that arrived
before the deadline. Of those, 162 changed the virtual destination to a
wrong position. For example, a one-bit change from +103 to +39 virtual
units still satisfied the travel checks.

Since `72f7db1` the owner sends the same 6,160-byte job to the primary
and a separate native worker. Each process keeps its own history.
Neither receives the fallback. The owner can collect replies in either
order without waiting. The sequence, observation count and signed Q19
correction must agree exactly before launch. A missing or contradictory
reply, a queued duplicate or a closed connection at the final check
keeps the guest destination and retires both histories. An unrelated
decision poll still advances the clock. A guest move outside the
short-step model ends prediction even if a smaller proposal is ready.

The [fault counts](../evidence/xne-arm-pursuit-replies.csv) cover eight
synthetic observations. Each used origin 1022 and fallback 1014. Each
trial changed one bit of the final 12-byte reply, including the sequence
and observation count. The earlier single-worker results and the
paired results used private socket pairs. The paired tests changed each
side separately. All 1,536 corruptions kept the fallback. Reproduce the
paired check with `python -m unittest tests.test_pursuit_watchdog -v`.

The ARM run used the same XNE-only Cortex-A7 test kernel as the
instruction measurements. The adapter checked PC and stack restoration
and flipped the bit after serializing the ARM result. Only the separate
verifier supplied the reference. All eight clean controls passed. All
768 changed replies kept the fallback. Three simulated periods later,
a fresh process pair accepted the +103 control at the new pose in
all 768 trials. The 49 instruction stops and the 2,154 unmodified
observations across 48 scenes retained their earlier decisions.

At `edf6eca` the owner stops both processes before waiting for either.
Median cleanup fell from 2.65 to 1.36 ms over 32 stalls. Median total
recovery was 1.08 ms slower than a single prebuilt worker. The extra
worker needs another 30,768-byte controller state, an input pair and
its own process resources. Both paths use the same C algorithm. Shared
input faults, common implementation errors and errors in the owner
remain possible. This is an offline check of an uncommitted decision.
Guest behavior after an interrupted drive still needs verification.

### Giving a guest rescan priority

**Waiting for the lens drive was too late in every recorded window.**
The [X-H1 2.15 emulator archive](xh1-startup-analysis.md#feedback-before-the-next-rescan)
contains 20 post-approach windows across 11 runs. A simulated tracking
decision 160,000 ticks after the frame lands before all 20 drives to
2048, but after 16 changes to rescan mode. At `6dded10`, polling the
tracker at those mode ticks left a staged 42-unit move eligible in all
16 cases. The manual abort would have ended prediction for the session.

At `ec4a02e` the offline owner can yield to an external guest event.
Dispatch `yield_to_guest` before any tracking decision at the same tick.
It discards the pending job and closes both channels without waiting.
The canceled deadline then produces no decision. The rescan belongs
to the guest throughout. Its 770–1,034 units of travel exceed the
256-unit tracking model. Never feed that command through the short-step
fallback. If a previously committed move is still underway, the owner
latches an abort. This cannot undo a launched move.

The owner refuses new tracking work until the old workers have exited
and `confirm_guest` receives a later command, its end tick and a matching
position reply on a new pose. The next exposure must start strictly
after that reply. Nine runs supplied a second approach. Five returned
to the same numeric position. All nine resumed with fresh workers in
each trial, including after a suspended primary. The first observation
at the new pose held in all 36 restarts.

#### Replay results

The [paired replay](../tests/replay_rescan.py) uses the
[archived timing and positions](../evidence/xh1-af-response.csv) and
[guest destinations](../evidence/xh1-af-observer.json). It supplies
two generated half-period exposures ending a period apart. A split
pulse of 48 followed by another produces a +42 correction. A centered
pulse holds. Two independent native processes must agree. Replies are
staged at an assumed 50,000 ticks from exposure end. The stall condition
suspends the primary before the second dispatch. The fallback stays
at the current position until the guest takes over.

| Trigger and input | Canceled before launch | Held at deadline | Launched before trigger |
|---|---:|---:|---:|
| Rescan mode, ready correction | 16 | 0 | 4 |
| Rescan mode, centered | 16 | 4 | 0 |
| Rescan mode, stalled primary | 16 | 4 | 0 |
| Contrast read, ready correction | 20 | 0 | 0 |

In the [individual results](../evidence/xne-pursuit-rescan.csv), negative
offsets mean the event preceded the tracking deadline. In the four
divergent cases, the mode tick was 13,093 ticks after launch. The
replay stops at launch. Later archived values in the table describe
only the unchanged run. No response to a substituted move was observed.

The earlier contrast read allows 99,464–103,657 ticks for delivery.
Adding 100,000 ticks of delivery delay would leave only 13 timely
reads. A delay of 25,000 ticks would make all mode changes too late.
These counts compare each timestamp plus delay to the deadline with
ties favoring the guest. The archive only covers reads followed by
rescans. An ordinary read could unnecessarily stop tracking and keep
it suspended indefinitely without a new confirmed drive. Leave this
trigger experimental. There is no verified event source or latency
bound on the physical camera.

Reproduce the deterministic controls on a POSIX host with a C compiler.
The tests also cover partial replies, ties, stale poses, unconfirmed
positions, exposure overlap and manual abort.

```sh
.venv/bin/python -m tests.replay_rescan > artifacts/replay-rescan.csv
cmp artifacts/replay-rescan.csv evidence/xne-pursuit-rescan.csv
.venv/bin/python -m unittest tests.test_pursuit_watchdog tests.test_xh1_response -v
```

### Moving the tracking exposure within a frame

Test the existing one-fifth-period processing window with a constant
exposure offset of zero, one sixteenth or one eighth of a period.
The offsets are 0, 50,000 and 100,000 virtual ticks. Keep the original
guest timestamps and scoring grid. Recompute the trailing exposure,
decision and settling times. Never extend a deadline on an old image.
Independent timing of a second image stream is a simulation assumption.

Compare rescan mode delivery with delays of 0, 25,000 and 50,000 ticks
and a missing mode with only the drive visible. Stop each branch at
its first changed decision. Pair the same 20 starts with a synthetic
alternative where the read is followed by neither mode nor drive.
Count retained corrections and conflicts. Use fresh native workers,
the previous two-pulse control and the same assumed 50,000-tick reply.

Separately compare ordinary tracking with no intervening guest scan.
Use generated textures and noise from seed 432000 and repeat with
seed 433000 and local rendered differences. Include fixed, moving,
reversing and occluded scenes at both contrasts. Score the same
original output ticks for every offset. Count moving error, holds
ending before the stop, later misses and reversals. Test mixed
exposures across occlusion boundaries. Keep sampling changes off
by default. There is no ordinary-read control from a camera.

#### Offset results

**Keep the original tracking schedule.** Both offsets covered every
rescan mode with immediate delivery. On higher-contrast moving targets
the smaller offset lost 26 of the original 29 three-frame holds and
gained one new hold. No schedule held a faint moving target.

The [event replay](../tests/replay_phase.py) at `c500dcc` starts a
separate pair of native workers at each confirmed position. Guest
takeover wins ties against dispatch, collection and launch. The
[timing counts](../evidence/xne-pursuit-phase.csv) give cancellations
at each stage and the remaining launches. The table counts cancellations
out of 20 for each signal. A cancellation is desirable on a rescan and
a lost opportunity in the ordinary control.

| Event delivered to the owner | Original | +50,000 ticks | +100,000 ticks |
|---|---:|---:|---:|
| Mode immediately | 16 | 20 | 20 |
| Mode after 25,000 ticks | 0 | 20 | 20 |
| Mode after 50,000 ticks | 0 | 16 | 20 |
| Drive alone, immediately | 0 | 16 | 20 |
| Ordinary control, yield on read | 20 | 20 | 20 |
| Ordinary control, wait for mode | 0 | 0 | 0 |

At +100,000 ticks, 16 immediate mode events preceded collection.
All ordinary reads preceded the second exposure's end. The two ordinary
controls share the same read and the same synthetic +42 proposal.
The replay omits both mode and drive on those branches. This verifies
the owner's event ordering. It supplies no estimate of how often a
physical camera reads contrast without scanning.

#### Tracking cost on fixed output ticks

The [motion results](../evidence/xne-pursuit-phase-motion.csv) use
256 simulated sequences per schedule. Each noise source supplies 16
textures at two contrasts on four trajectories. Half-period exposures
use half the short-exposure noise amplitude. Each of eight hidden
shutter samples contributes a uniform 128 before gain and noise.
The two native workers must agree before moving. Leave enough time
for a full 256-unit move and pause before release, even for a short
proposal. In these trials the lens stayed still on fixed scenes. No
move went in the wrong direction or began from a fully or partly
hidden exposure.

| Offset in ticks | Moving holds / 128 | Moving error sum | Later misses | Reversals | Trials with fewer / more misses |
|---:|---:|---:|---:|---:|---:|
| 0 | 29 | 124,547 | 2,607 | 62 | — |
| 50,000 | 4 | 123,533 | 2,654 | 59 | 21 / 64 |
| 100,000 | 0 | 125,573 | 2,683 | 64 | 19 / 71 |

The moving columns score the outbound leg once on the move profile
and the return once on reverse. Sum absolute errors over eight samples
per leg. A hold requires three consecutive errors within 32 before the
eighth sample. Later misses cover the 32 outputs from visibility through
release on every profile. The zero-offset results agreed with the
separate in-process integer replay on moves, reversals, misses, final
error and moving scores in all 256 trials.

For texture 432001 the first move starts 2.2 periods after motion
begins, from 1022. At the third output the target is 1168. The first
three in-tolerance errors are −31, +27 and −21. Shifting by 50,000
ticks makes them −48, +32 and −16, even though the final error drops
from 18 to 5. At the assumed acceleration of 360, the greatest possible
displacement by output three is `180 × (0.8 − offset / 800000)²` when
launching from rest after sample two. Reaching 113.5 units before
rounding allows at most 4,739 extra ticks. The last four mode events
need 13,093. A fixed delay cannot satisfy both constraints for this
launch. Changing the forecast distance alone cannot recover that sample.

These are Mac replay results with independent exposure timing, synthetic
views and no live firmware or hardware. To reproduce the motion table,
group each source by contrast, profile and offset. Sum the metrics and
compare misses to offset zero on the same texture. Use the two local
TIFFs in the same order as the previous [low-light trials](evaluation.md#three-frame-motion-results).

```sh
.venv/bin/python -m tests.replay_phase > artifacts/phase-timing.csv
cmp artifacts/phase-timing.csv evidence/xne-pursuit-phase.csv
.venv/bin/python -m tests.replay_phase --motion
.venv/bin/python -m tests.replay_phase --renders third.tif fourth.tif
.venv/bin/python -m unittest tests.test_pursuit_watchdog -v
```

### A temporary pause on contrast reads

Test a read as an early warning at the original exposure timing.
Forbid a tracking substitution until a whole fresh exposure starts
strictly more than a quarter period (200,000 ticks) after the latest
delivered read. This assumed interval exceeds the longest archived
read-to-drive gap of 166,558 ticks. Preserve the guest's destination
and the normal deadline. Only a mode or drive triggers full handoff.
Keep observing while paused, with the same pose checks and no replay
of an old proposal. Measure how soon a new correction qualifies if
there is no rescan. Include a centered control and late read delivery.

Repeat the previous generated and rendered-noise trials with zero
offset. Use synthetic ordinary reads at the two first-speed rescan
frame indices, a single read two frames into the moving leg, and a
read every frame. Include a no-read control. Compare changes in
three-frame holds, misses, wrong moves and reversals. Treat frequent
read starvation as a deployment risk. These timings and the absence
of an intervening drive are hypotheses in the ordinary controls.

#### Read pause results

**Leave this warning opt-in.** At `eb36740` the Mac owner discards a
pending correction when it receives a contrast read before or at the
launch tick. The deadline never moves. Valid observations can still
contribute to the native workers' history at the same pose. Each new
read restarts the pause. A guest move, worker failure or actual
handoff still retires both histories. The pause cannot stop motion
that has already started.

In the [timing replay](../evidence/xne-pursuit-reads.csv), immediate
mode changes canceled 16 staged moves. The warning held the other
four at their original deadlines until the mode arrived. With only
the drive and the warning available, all 20 held until the drive.
A warning delay of 99,464 ticks still covered all 20 in both cases.
One tick more lost four, including all the late modes. At 100,000
ticks, seven launched early without a mode signal. Stop the replay
at the first substituted move. These limits only describe the archive.

With both mode and drive omitted, all 20 timely warnings suppressed the
+42 proposal. The next identical pulse held and the second confirmed
+42 again. A centered next view held, and a strong opposite view moved
the other way in the native unit test. No guest position confirmation
was fabricated to resume after an ordinary read.

#### Cost of ordinary reads

The [motion comparison](../evidence/xne-pursuit-reads-motion.csv) uses
the previous 256 trials per schedule and unchanged output times. The
no-read control matched every prior zero-offset score. The pair uses
the two read times from `move_1` across every profile, at output indices
22 and 42 from zero. Other schedules deliver reads 60,536 ticks after
the selected output. The outbound and return schedules each supply
one read two periods after the respective leg begins. Both schedules
also run on the stationary and hidden controls. All ordinary branches
are synthetic. None establishes how often the guest reads contrast.

| Ordinary reads | Moves | Moving holds / 128 | Holds lost / gained | Later misses | Reversals |
|---|---:|---:|---:|---:|---:|
| None | 460 | 29 | 0 / 0 | 2,607 | 62 |
| Pair | 456 | 29 | 0 / 0 | 2,659 | 63 |
| Outbound | 490 | 8 | 25 / 4 | 2,658 | 79 |
| Return | 455 | 20 | 9 / 0 | 2,651 | 67 |
| Every frame | 0 | 0 | 29 / 0 | 5,120 | 0 |

The pair retained the same 29 moving holds but added misses in 22
trials, 19 of them on the occlusion profile. Every-frame reads stopped
all tracking. No schedule produced a wrong-direction move, a launch
on a partly or fully hidden exposure, or a move on a fixed scene.
No faint moving target held for three frames.

The outbound warning lost all 19 outbound holds. Each first launch
shifted from 2.2 to 3.2 periods after departure at position 1022.
With this timing, even a perfect forecast cannot recover a three-frame
hold before the eighth output under the current [travel model](../tools/xh1_loop.py).

- Output four needs at least 161.5 units of travel including rounding.
  At acceleration 360, the most possible in 0.8 periods is 115.2.
  The only remaining three-output window is five through seven.
- Output five needs 209.5 units. Starting another step at 4.2 would
  require the first step to settle before the shortest exposure at
  3.875. That caps the first step at `360 × ((3.875 − 3.2 − 0.25) / 2)²`,
  or 16.26 units rounded up. Even adding 115.2 cannot reach output five.
- A first step reaching 209.5 units cannot settle by 4.875, so the
  next launch is no earlier than 6.2. Output six needs 257.5 units,
  beyond the 256-unit cap on the first step.

Earlier reliable motion evidence or a more specific guest warning
would address this case. Increasing the forecast distance after a
missed launch cannot. The motion limits and signal latencies are
unverified on the X-H1.

Reproduce with the same local noise pair and seeds as the offset test.
Sum metrics by contrast, profile and schedule across both noise sources.
Compare misses and holds against the same seed and profile without reads.

```sh
.venv/bin/python -m tests.replay_phase --reads > artifacts/read-timing.csv
cmp artifacts/read-timing.csv evidence/xne-pursuit-reads.csv
.venv/bin/python -m tests.replay_phase --motion --ordinary
.venv/bin/python -m tests.replay_phase --renders third.tif fourth.tif --ordinary
.venv/bin/python -m unittest tests.test_pursuit_watchdog -v
```

### First-frame departure test

On the earlier 432000 and 433000 outbound trials, all 32 higher-contrast
textures gave positive first-frame phase estimates inside the 32-unit
tolerance. None of the 32 faint textures supplied a single-pair phase
estimate. Test whether the gradient can corroborate a small early step.
Use the existing native tracker as a control. Leave it unchanged.

Require two consecutive long observations near center (gradient within
eight, phase within 32), then a long single-pair hold with a gradient
of at least 28 in the phase direction. Require the same pose throughout.
Try the smallest whole correction beyond the deadband, 33 units.
Compare leaving subsequent decisions to native tracking against aiming
2.5 periods past the next capture using the change in estimated subject
position. On a fresh near-center observation following that forecast,
test one more period of lead if the estimated motion continues. Break
the chain on loss, unexpected position, reversal or a veto. No rule
can see the future trajectory or warning schedule.

Use new generated and rendered-noise sets starting at 434000 and
435000. Test both contrasts at speeds ±32, ±40, ±48, ±56 and ±64.
Pair continued travel with a sudden stop at the first output and
require identical decisions through that exposure. Compare no warning
against an ordinary read at the second output plus 60,536 ticks.
Check three-frame holds before output eight, moving errors, overshoot,
reversals, stopped recovery, stationary launches and lateral motion.
Measure clearance against all 20 recorded relative read and mode times
shifted to output two. This is a timing stress test. No recorded guest
behavior is assumed to follow a changed move. Keep any change offline.

#### Limit an existing first move

The initial 434000 and 435000 tests uncovered 16 native moves already
in progress or settling at the earliest shifted mode change. Adding
small moves on a native hold does nothing about these. In the absence
of a warning, higher-contrast moving holds fell from 66 with the native
tracker to 51 with the forecast.

On fresh seeds 436000 and 437000, compare all three rules with a
fourth that only shortens an existing native move. After at least
one centered long view (same eight-unit limit), cap a single-pair
move from the same pose on the very next long exposure to 33 units.
Leave holds unchanged. Check the same speed grid, warning and stop
controls. Count how many early moves are still settling at the earliest
shifted read and mode change. Compare matched tracking accuracy and
overshoot as well as clearance. The rendered residual bank is reused.

#### Check the one-unit stop boundary

At 1022 a +64 departure followed by a stop leaves 33 units of error
after a +33 correction. The same step after a negative departure can
end inside tolerance. The longest whole step settling by the earliest
shifted read is 34. Check both caps against the unmodified tracker
from 1022, 1024 and 1026 on new higher-contrast textures from 438000
and 439000, with both signs of speed 64 and the same matched timing
and stop controls. Compare the actual eight output samples including
later corrective moves. A difference at this artificial boundary
cannot establish a physical lens limit.

#### Departure results

**Keep the native default.** The [Mac replay](../tools/check_xh1_departure.py)
at `01d7a2b` found an early motion signal. Acting on it helped when
an ordinary read blocked the second decision. Without that interruption,
an early move sometimes cost the tracker its best chance to focus.

The [pilot](../evidence/xne-departure-pilot.csv) and
[fresh comparison](../evidence/xne-departure.csv) use the same rules.
Short adds a 33-unit move when the native tracker would hold. Lead also
checks the first eligible view after settling and uses the forecast
only for continued motion at an estimated 20 units per period or more.
Cap only limits a move the native tracker already requested. These
are in-process host variants. The native C worker stays unchanged.

Each fresh row below covers 320 higher-contrast trials per condition.
Moving holds require three consecutive errors within 32 on outputs
one through seven. Sum absolute error over all eight outputs.
The stop score requires outputs six through eight all within tolerance
on the paired sudden stop. An overshoot counts any commanded endpoint
more than 32 beyond that stop, including travel ending after output eight.

| Rule | Warning | Moving holds | Moving error | Stop recoveries | Overshoots |
|---|---|---:|---:|---:|---:|
| Native | No | 73 | 125,346 | 275 | 51 |
| Short | No | 17 | 143,091 | 281 | 2 |
| Lead | No | 50 | 138,180 | 281 | 2 |
| Cap | No | 73 | 128,662 | 262 | 49 |
| Native | Yes | 29 | 175,004 | 290 | 5 |
| Short | Yes | 30 | 150,461 | 281 | 2 |
| Lead | Yes | 63 | 145,550 | 281 | 2 |
| Cap | Yes | 29 | 177,292 | 277 | 3 |

With the warning, Lead gained 35 moving holds and lost one. Without
it, Lead gained 13 and lost 36. The estimator receives the same
continuous synthetic motion through the first exposure for both
futures. A warning vetoes only the second decision. It cannot cancel
an earlier launch. This isolates one ordinary read, without a guest
rescan or a measured processing delay. Neither the read schedule nor
the future trajectory enters the forecast.

Native moved early in 17 trials and Short and Lead in 220 each.
The same 17 native moves overlapped the earliest shifted mode time
for all three rules. Cap shortened those moves and cleared all 17.
None of the four rules moved on any of its 320 fixed-depth controls,
including lateral shifts. No wrong-direction launch occurred. All
four rules missed every faint moving hold.

#### Clearance and stopped subjects

For the [boundary comparison](../evidence/xne-departure-boundary.csv),
the earliest relative read was 56,343 ticks after output two. The
maximum step from rest at 1.2 that settles by that read is
`360 × ((1 + 56343/800000 − 0.2 − 0.25) / 2)²`, about 34.64.
After rounding the settling time up, a 34-unit step leaves 4,633 ticks.
A 35-unit step misses by 2,545. Comparing with the earliest event
covers all 20 shifted offsets when the step finishes on time.

Across 192 higher-contrast speed-64 starts, 42 native moves overlapped
the earliest read and mode times. Both caps cleared them. Without
a warning, 140 native trials held the last three outputs on a stop.
The 33-unit cap lost 23 of those and gained one. The 34-unit cap
kept all 140 and gained one. With the warning the counts were 188,
166 and 189 respectively. These tests reuse the same textures at three
starting positions. At 1026 a negative departure gives the mirrored
one-unit miss seen at 1022 for a positive departure.

**Clearance still costs tracking accuracy.** With continuous speed-64
motion and no warning, the 34-unit cap increased total error from
103,535 to 109,290. No rule held three moving outputs at that speed.
The timing model omits the costs of repeating the phase and gradient
estimates. Nothing here establishes an X-H1 deadline or a safe drive.

Run each seed with its matching noise source. The pilot used the first
three rules. Repeat the last two commands for 1024 and 1026. For the
main tables group by contrast, rule, absolute speed, warning and stop
across both noise sources. For the boundary table retain the speed
sign and initial position, matching changes to native by seed.

```sh
.venv/bin/python -m tools.check_xh1_departure --seed 434000
.venv/bin/python -m tools.check_xh1_departure --seed 435000 --renders third.tif fourth.tif
.venv/bin/python -m tools.check_xh1_departure --seed 436000
.venv/bin/python -m tools.check_xh1_departure --seed 437000 --renders third.tif fourth.tif
.venv/bin/python -m tools.check_xh1_departure --seed 438000 --boundary 1022
.venv/bin/python -m tools.check_xh1_departure --seed 439000 --boundary 1022 --renders third.tif fourth.tif
```

### Fresh observation after a short step or a veto

Test a single extra short exposure closing halfway between ordinary
outputs. Allow it after a 34-unit cap on an existing native move or
after an ordinary contrast read vetoes a correction. Use the previous
warning at output two plus 60,536 ticks. With the 200,000-tick pause,
a shutter open from 2.375 to 2.5 is clear. Keep the 0.2-period processing
lag and the ordinary output grid. The extra exposure consumes a separate
noise tile. This is a hypothetical scheduling capability. An actual
rescan still requires full handoff.

Compare native, the 34-unit cap, a fresh forecast after the cap alone,
and refresh after either trigger. Require a fresh strict phase estimate
beyond 64 in the proposed direction and continued motion estimated
at 20 or more units per period. Estimate speed from exposure midpoints.
Aim 2.5 periods after the extra image, within the original 256-unit
limit. On a changed move reset the native history. Allow one follow-up
using fresh evidence at the next settled exposure, aiming 1.5 periods
ahead. Never tell the integer tracker that the half-period observation
landed on an ordinary output.

Use 440000 with generated noise and 441000 with rendered differences,
the previous speed grid, both contrasts, fixed depth and lateral shifts
from 1022. Compare continued motion with identical observations through
a stop at output one or 2.5. Check initial clearance, moving holds,
errors, stop recovery and overshoot. Keep timing unchanged without a
trigger. Require causal decisions, with no foreknowledge of the stop.
A loss on abrupt stops keeps the new rule experimental.

#### Recovery after a canceled move

In the initial 440000 and 441000 trials with a warning, a stop at
output 2.5 produced overshoot beyond 32 in 308 of 320 higher-contrast
native runs. A fresh short view led to only 21 new moves during
continued motion. Before adding more exposures, test how much of the
failure comes from continuing to predict across a canceled move.

Use independent textures from 442000 and 443000. Keep the previous
speed grid, noise sources, gains, scores, fixed and lateral controls.
Compare unchanged native tracking with the 34-unit cap and three
alternatives on top of the cap. After a veto of a nonzero move,
either start fresh with no native history or limit the forecast on
the next single-pair move to 16 or 32 units beyond the measured phase.
Only shorten travel. Limit once, on the next frame at the same pose.
Do not change the schedule or add an exposure. Include no-warning
controls. Retain the moving errors and lost holds beside the stop
results, even if a shorter move eliminates overshoot.

#### Shorten only after evidence of slowing

With the warning present, resetting after a canceled correction on
442000 and 443000 raised late-stop recoveries from 16 to 302 of 320.
Moving holds fell from 31 to zero. On the generated subset, velocity
ratios from three observations overlapped across stops and continuing
subjects. Test whether that weak signal can preserve moving holds.

Use fresh seeds 444000 and 445000. Compare native, cap34 and reset
against two selective rules. Require three consecutive long single-pair
observations at the same pose, with the middle move vetoed. Use the
gradient on the first when available, otherwise phase. Use phase for
the next two. Require initial motion of at least 20 in the proposed
direction. If the latest change is below seven eighths of the previous
change, trim only the projected lead. A stricter control requires a
drop below three quarters. Neither rule may lengthen a step, override
a reversal, change a hold or reuse the comparison on another frame.

Add a stop at output three. That stop occurs after every sample used
by the first post-veto decision. Compare paired prefixes through its
launch and report the cost on subjects still moving. Use the previous
no-warning, lateral and faint controls.

#### Refresh and recovery results

**Keep the existing default.** After a warning at output two, checking
for a drop in speed helped when subjects stopped. It also cut useful
travel on steadily moving subjects. The three-frame hold count alone
misses that regression.

The [host replay](../tools/check_xh1_refresh.py) at `8815bbc` compares
the native integer predictor with four variants on the final seeds.
All variants cap the initial move as in the preceding boundary test.
Reset starts with new native state after a nonzero proposal is vetoed.
Slow and Strict remove one forecast's lead if estimated speed falls
by more than 12.5% and 25% respectively. They keep the correction for
the measured distance. Neither needs a second exposure within a period.

Each column in this table uses 320 higher-contrast trials. The warning
arrives 60,536 ticks after output two. The veto applies at the original
launch deadline of 160,000 ticks after that output. On continued
motion, sum absolute error over outputs
one through eight. Count a hold only if three consecutive outputs are
within 32 before output eight. Stop recovery requires outputs six
through eight all within 32. Each stop time is relative to departure.

| Rule | Moving holds | Moving error | Recovered at stop 1 | Stop 2.5 | Stop 3 |
|---|---:|---:|---:|---:|---:|
| Native | 24 | 173,580 | 287 | 30 | 13 |
| Cap 34 | 24 | 176,268 | 288 | 27 | 11 |
| Reset | 0 | 246,842 | 290 | 291 | 289 |
| Slow | 24 | 202,631 | 288 | 171 | 90 |
| Strict | 24 | 190,140 | 288 | 135 | 50 |

At stop 2.5, Slow gained 144 recoveries and lost three against Native.
Reversals fell from 288 to 152 and overshoots beyond tolerance from
295 to 153. On continued motion it preserved exactly the same 24
holds, all at speed 32. It increased error on 109 trials, reduced it
on three and raised total error by 16.7%. Without a warning both
selective rules matched Cap 34, including 71 moving holds. No rule
achieved a moving hold at low contrast.

The stop at output three is invisible through the first post-veto
decision. All treatments issued identical moves up to that launch in
the corresponding stopped and moving cases. Gains there show the
effect of shorter travel even when the subject has given no evidence
of stopping. They cannot establish detection of an actual stop.

The [paired counts](../evidence/xne-refresh.csv) also cover two earlier
comparisons on separate seeds.

- **Extra view.** In 320 higher-contrast moving trials with a warning,
  Retry attempted 315 short exposures and launched 21 new corrections.
  Only one led to a follow-up. It held 30 moving targets against 31
  for Native and added six reversals. Refresh, which only takes an
  extra view after a capped step, launched once in 13 attempts.
- **Recovery.** With a warning and a stop at 2.5, limiting lead to 16
  and 32 units recovered 296 and 134 trials respectively, against 16
  for Native. Both limits lost all 31 native moving holds. Reset
  recovered 302 stops and also lost all 31 holds.

All 64,640 trial rows reproduced on a second run. No variant moved
on a fixed-depth control, including lateral shifts, or launched in
the wrong direction. All capped first moves settled by the earliest
shifted read. These are repeated simulations of synthetic paired views
and assumed timings. They do not measure physical camera behavior,
stock AF performance, actual rescan delivery or target processing cost.

To reproduce, pair the two outputs for each experiment. The rendered
noise inputs are the same local pair as in the departure test. Group
by contrast, rule, warning and stop time. Treat zero speed as fixed,
including lateral shifts. Sum counts and absolute error. Compare each
trial to native at the same seed, speed, contrast, shift, warning and
stop. The five speed-specific hold columns pool both signs. The busy
column counts trials still in the first move or its settling pause
at the earliest shifted read. Overshoot uses commanded endpoints.

```sh
.venv/bin/python -m tools.check_xh1_refresh --seed 440000
.venv/bin/python -m tools.check_xh1_refresh --seed 441000 --renders third.tif fourth.tif
.venv/bin/python -m tools.check_xh1_refresh --recovery --seed 442000
.venv/bin/python -m tools.check_xh1_refresh --recovery --seed 443000 --renders third.tif fourth.tif
.venv/bin/python -m tools.check_xh1_refresh --selective --seed 444000
.venv/bin/python -m tools.check_xh1_refresh --selective --seed 445000 --renders third.tif fourth.tif
.venv/bin/python -m unittest tests.test_xh1_refresh tests.test_xh1_departure -v
```

### Checking a slowdown against a centered image

Test whether the same scene, viewed through different amounts of
defocus, can explain an apparent change in speed. Use an earlier
centered pair as the only reference. Require a strict single-pair
estimate within 32 and a gradient within eight. Fit the following
three long observations at the same pose using the simulated disc
geometry. The middle correction must have been vetoed. Do not use
the underlying scene, subject speed or future images in a fit.

On generated textures from the previous seed 444000, a pilot fit
estimated the last change to be below 80% of the preceding one in
129 of 160 stops at 2.5 and zero of 160 steady departures. These
counts include ineligible moves. Sideways motion by one pixel per
period spoiled the fits. The pilot informed the thresholds below.

Freeze a two-unit grid from −220 through 220. Reject endpoint fits
and agreement below 0.75. Require three estimates in the proposed
direction and a first increment of at least 20. Compare cutoffs of
80% and 75% with Native, Cap 34 and the previous Slow rule. Only
shorten projected lead, once. Retain the paired warning, no-warning,
stop, faint, stationary and lateral controls from the selective test.
Use new seeds 446000 and 447000. Count false shortenings on steady
motion against Cap 34, as well as actual stop recoveries, error,
reversals and holds. A stop at three must still be indistinguishable
from continued motion at the decision.

Stress the same frozen fit on independent seeds 448000 and 449000.
Include simultaneous lateral and depth motion, different defocus
scales and a mismatch in the simulated pupil shape. Keep the estimator
on the original disc. Preserve the native default until there is
evidence beyond the simulated optics. No physical calibration or
new firmware signal is assumed.

For the stress panel, use both signs of speeds 32, 48 and 64 at
higher contrast with the warning. Pair steady motion and a stop
at 2.5. Compare the capped baseline, Slow and both fit thresholds.
Change one condition at a time from the matched disc. Scale radius
by 0.9 or 1.1, replace the disc with a square pupil sampled on the
same grid, or add horizontal drift of a quarter pixel or one pixel
per period. Apply fractional drift by linear interpolation at the
end of each exposure. Also include a noiseless matched control.

#### Separate horizontal drift from a change of focus

On the first mismatched panel, the 80% rule shortened 17 of 192
steady moves at a quarter pixel of lateral drift per period. Five
moving holds were lost. At a whole pixel per period it rejected
every fit. Test alignment before deciding to shorten the forecast.

Find the horizontal shift of the summed views relative to the
reference using normalized correlation over integer lags −4 to 4.
Reject an endpoint. Search the adjacent interval toward the stronger
neighbor. For each blur hypothesis, interpolate two shifted templates
by the amount minimizing the same residual product. Require the
same 0.75 agreement and the original velocity tests. Test 80% and
75% on new stress seeds 450000 and 451000. Retain the unaligned 80%
rule and Cap 34 as paired controls. Add the opposite drift signs and
a half pixel per period. Check the matched disc again at all five
speeds with seeds 452000 and 453000. Compare false shortenings and
lost holds as well as stop recovery.

#### Optical slowdown results

The [blur check](../tools/xh1_blur_fit.py) improved recovery when a
subject stopped partway through the last observed interval. Sideways
motion still caused false slowdowns. Keep the native tracker as the
default. Native here is XNE's existing predictor. No stock firmware
or physical lens was measured.

Use the same warning, tolerance and eight outputs as in the
[recovery tests](#refresh-and-recovery-results). Each row below
summarizes 320 higher-contrast trials per condition. Compare rules
within a panel, since the panels use different textures and noise.
False trims count shortened moves on continued motion. A dash
indicates a rule without the optical check.

| Panel | Rule | False trims | Moving error | Moving holds | Recovered at stop 2.5 | Stop 3 |
|---|---|---:|---:|---:|---:|---:|
| First | Native | — | 174,724 | 33 | 28 | 11 |
| First | Cap 34 | — | 176,510 | 33 | 27 | 10 |
| First | Slow | — | 202,337 | 33 | 165 | 86 |
| First | Fit 80% | 3 | 177,354 | 33 | 230 | 12 |
| First | Fit 75% | 0 | 176,510 | 33 | 144 | 10 |
| Second | Native | — | 175,855 | 26 | 21 | 8 |
| Second | Cap 34 | — | 178,222 | 26 | 21 | 8 |
| Second | Fit 80% | 0 | 178,222 | 26 | 226 | 8 |
| Second | Aligned 80% | 0 | 178,222 | 26 | 227 | 8 |
| Second | Aligned 75% | 0 | 178,222 | 26 | 147 | 8 |

In the second panel, Aligned 80% shortened 218 moves in 298
eligible stop-2.5 trials. Against Cap 34 it gained 206 recoveries
and lost none. Overshoots beyond 32 fell from 308 to 95. It left
all 299 eligible steady moves alone. At stop three the observations
were identical through the decision and only eight trials recovered.
The check never activated at low contrast or without a warning.
It cannot recover a target that the original detector never finds.

**Horizontal motion.** Each row below has 192 steady and 192 stopped
trials from the second stress panel. Drift is in pixels per period.
The first three result columns count recoveries at stop 2.5. The
last two report the cost of Aligned 80% on steady motion relative
to Cap 34.

| Drift | Cap 34 | Fit 80% | Aligned 80% | False trims | Lost moving holds |
|---:|---:|---:|---:|---:|---:|
| −1 | 21 | 21 | 138 | 2 | 0 |
| −0.5 | 27 | 27 | 70 | 4 | 0 |
| −0.25 | 40 | 72 | 104 | 9 | 1 |
| 0 | 29 | 125 | 130 | 1 | 0 |
| +0.25 | 47 | 77 | 115 | 10 | 5 |
| +0.5 | 23 | 23 | 82 | 7 | 1 |
| +1 | 11 | 11 | 114 | 3 | 2 |

At +0.25 the stricter cutoff still lost two holds and recovered
97 stops. Reducing the simulated blur radius by 10% cost all three
optical rules three previously successful stop recoveries each.
The matched tests share the renderer's assumed optics. Drift is a
horizontal translation after exposure, with interpolation and wrap
at the edges. The tests omit motion during readout, changing scene
content and physical lens calibration.

**Implementation and cost.** For each signed blur candidate, filter
each plane of the reference separately to get predictions a and b.
Minimize the sum of (z − a)(z − b) over the current pair z after
column centering. This avoids the squared noise term of a single
reference under independent noise. Require positive cross products
and sum(z(a + b)) ≥ 1.5 √(sum(ab) sum(z²)). This is an agreement
test, not a calibrated probability. Registration narrows the common
support from 44 × 60 to 44 × 52. A gap, pose change, invalid pair or
short exposure drops the history. Only the next forecast after a
veto can be trimmed to the measured phase.

Three saved pairs occupy 18,432 bytes plus 6,144 for the current
pair. The cached float64 kernels occupy 88,400 bytes. On the M2
Mac with Darwin 27.2 arm64, Python 3.13.7 and NumPy 2.5.5, a warmed
fit took 0.39 ms median and 0.42 ms p95. Alignment raised those to
2.00 and 2.13 ms. These are 200 calls after ten warmups using the
unit test's seed 518, reference at zero and errors 36, 84 and 120
without drift. A separate warmed call peaked at 1,836,329 and
3,115,737 additional bytes respectively under tracemalloc. These
host measurements exclude input generation, scheduling and the
rest of the controller. Target time and memory remain unknown.

**Reproduction.** Run `.venv/bin/python -m tools.check_xh1_refresh`
with the mode and `--seed` below. For the second seed in each row,
add `--renders third.tif fourth.tif` using the same private noise
inputs as in the recovery tests. All scenes are generated. Each
run reproduced its raw CSV byte for byte. The 82,048 rows include
paired conditions and repeated textures.

| Code | Mode | Generated noise | Render residuals | Aggregates |
|---|---|---:|---:|---|
| `4ec1e08` | `--optical` | 446000 | 447000 | [First panel](../evidence/xne-blur-fit.csv) |
| `4ec1e08` | `--stress` | 448000 | 449000 | [First stress panel](../evidence/xne-blur-fit.csv) |
| `9182598` | `--drift` | 450000 | 451000 | [Second stress panel](../evidence/xne-blur-alignment.csv) |
| `9182598` | `--aligned` | 452000 | 453000 | [Second panel](../evidence/xne-blur-alignment.csv) |

Sum counts across noise sources and speeds within case, contrast,
rule, warning and stop. Group zero-speed controls under `fixed`.
Pair each trial with Cap 34 on the same inputs for gains and losses.
An empty field means the metric was unavailable. Eligibility, match
and shortening counters are zero for rules without a blur fit.

### Silent frame loss after a focus move

**An omitted observation used to preserve a stale velocity estimate.**
At `56baa9f`, both native workers moved 103 virtual units on the first
pulse. The lens settled 1.520 periods after capture, in time for a
short exposure ending at period two. Skipping that exposure without
calling the tracker and delivering the next pulse at period three
produced a 164.93-unit forecast. Explicitly reporting the missing pair
gave a 103-unit direct correction. Both workers shared the error in
both directions. Comparing their replies could not detect it.

Since `0c06b90` the [integer controller](../runtime/pursuit.c) uses
velocity only on the first available settled exposure. At the same
pose that requires consecutive frames at the same position. After a
move, use the pause model's launch delay, acceleration and settling
time. A short exposure ending two periods later is possible when

```text
0.2 + 2 sqrt(distance / 360) + 0.25 ≤ 2 − 0.125
distance ≤ 90 × (57 / 40)² = 182.75625 virtual units
```

The last such distance is 95,816,908 in Q19. One more Q19 unit
requires waiting until period three. The [portable test](../tests/arm_pursuit.c)
checks both sides in both directions. The [worker test](../tests/test_pursuit_watchdog.py)
also checks actual simulated travel of 103 and 207 units. A later
observation can still give a direct correction. The owner must check
the exposure times and preserve frame numbering through missing inputs.
The rule cannot detect stale pixels relabeled as a fresh frame.

#### Transport replay

Run the [paired replay](../tests/replay_pursuit_loss.py) from the
repository root. The second command uses the private noise inputs
from the other paired-view experiments. To reproduce the original
failure, use this test with the earlier controller at `56baa9f`.
It emits the rows and exits with an error if any pair differs.

```sh
.venv/bin/python -m tests.replay_pursuit_loss --seed 454000
.venv/bin/python -m tests.replay_pursuit_loss --seed 455000 --renders third.tif fourth.tif
```

Each noise source uses 16 generated textures at two contrasts, gain
0.125, four profiles and four ways of dropping one frame in four.
Run each case with the missing-pair callback and again with that call
omitted. Compare observation counts, signed proposals, lens steps and
sampled positions. Include 256 paired full-delivery controls. The
[aggregate counts](../evidence/xne-pursuit-loss.csv) group by noise,
contrast, profile and drop phase. They compare the silent runs before
and after the fix. Earlier mismatches occurred on 28 generated-noise
and 22 rendered-noise runs, all at higher contrast. The corrected
runs matched explicit loss on all 1,024 pairs. Full-delivery and
explicit-loss scores were unchanged. Repeated CSVs matched byte for
byte.

| Dropped-frame trials | Before | After |
|---|---:|---:|
| Runs disagreeing with explicit loss | 50 | 0 |
| Virtual moves | 1,437 | 1,401 |
| Direction reversals | 201 | 178 |
| Visible frames outside ±32 | 12,222 | 12,159 |
| Moving holds over 512 scored legs | 56 | 56 |
| Summed absolute error on those legs | 541,677 | 542,770 |

Moving scores count the outbound leg once and the return leg once.
A hold requires three consecutive samples within 32 before the stop.
Two return holds were lost and two were gained. Six trials missed more
visible frames and 18 missed fewer. The change restores consistent
loss handling. Moving error increased 0.20%, so the change does not
establish better tracking accuracy.

#### ARM replay of the changed cases

On the M2 Mac, the local Cortex-A7 Unicorn adapter ran all 50 formerly
divergent trials plus eight faint controls at drop phase zero, one
per profile and noise source. Use the same soft-float Clang settings
as the [phase window tests](#reusing-overlapping-phase-windows).
The Mac owner submitted only delivered pairs and used a hold at the
current position as fallback. The native verifier ran independently.
A separate native reference received every explicit loss notification.
All 1,860 delivered observations agreed on count and proposal across
the three paths. The owner accepted 259 moves. The [ARM measurements](../evidence/xne-arm-pursuit-loss.csv)
peaked at 333,948 instructions per call and 1,800 bytes of stack.
With one frame in four missing, these trials do not exercise a full
six-frame retry. Keep the 700,000 simulation cutoff. The separate
portable test passed under ARM emulation and native address and
undefined behavior sanitizers.

Only XNE ran in this experiment. A gap in real guest feedback could
also conceal another drive or a subject change. Actual input timing,
physical settling, guest fallback and recovery remain unverified.
