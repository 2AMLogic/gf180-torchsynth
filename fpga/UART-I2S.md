# UART control and I2S playback in source RTL simulation

Run from the repository root with Python 3.11+, Verilator 5.050, GNU Make, a C++ compiler, Icarus Verilog and vvp. The runner creates a fresh directory inside the supplied work directory. Verilator compiles the clock-gated `one_shot_voice_top` as a separate simulation model so idle UART clocks need less evaluator work. The runner uses the original whole-voice sources and runs two independent UART scripts plus a directed serializer bench.

```sh
python3 tb/run_fpgaio.py --workdir out/fpgaio --record fpga/reports/uart-i2s-simulation.json
```

The [evidence record](reports/uart-i2s-simulation.json) gives the measured runtime, tool versions, source and fixture hashes, per-render counts and capture hashes. Scope is PDK-free source RTL simulation. Physical bring-up is tracked in [#579](https://github.com/2AMLogic/gf180-torchsynth/issues/579).

## From patch commit to playback

The host uses protocol v2 over full-duplex UART 8N1, waiting for each response. The testbench shifts every request onto RX and independently samples every TX bit. The host compares replies with the Python protocol mock. A persistent byte-receiver model supplies the expected session state and render gate, and checks the mock’s replies. The byte model also handles junk, corrupt CRCs and incomplete frames. The bench checks the reply bytes and receiver state after each exchange. READY advertises a 1,024-byte maximum payload, one outstanding request and a 2 ms patch timeout. Successful HELLO responds with the registered READY opcode, 0x02.

`patch_control` validates the frame, patch binding, pass, offset and length. With its streaming port enabled, it retains the **admitted frame** in the existing payload RAM, sends bytes with valid/ready, then acknowledges the chunk. At the pass-1 trigger the wrapper snapshots all 78 committed words through the bank read port. It forms envelope lengths, selects modulation columns, applies mixer and VCO entries, and schedules the six envelope engines through the replay controller. The bench checks the entire snapshot before the control walk. Each completed little-endian C8 word clocks one audio sample through the existing voice schedule. A stalled byte stream, including a split inside a binary32 word, preserves that position.

The sentinel is the existing `voice:binding-distinct` fixture derived from `special:stress`. Its wire derivative `voice:binding-distinct/q10.21/slot0` encodes all physical values with the protocol's half-even saturating Q10.21 codec. The runner *decodes those exact words* before calling the existing whole-voice fixture builder and frozen fixed model. This matters for envelope times that the model can otherwise accept at higher precision. The host supplies the two VCO and two LFO initial turns, ADSR power shadows and epsilon, LFO weights, both exp2 frequency streams, VCO2 partials and tanh shadows, and the fixed-model C8 stream for sound index zero. Only admitted UART bytes reach the noise converter. The bench checks each byte against that C8 source on both passes.

Pass 1 measures the peak. Pass 2 renders the same 176,400 positions using a fresh 705,600-byte stream. The wrapper stores the released signed Q2.21 samples in an external-to-core playback RAM. The player starts only when the core reports completion and the current render has filled the RAM. A fresh pass 1, RESET or binding discard invalidates the playback generation. Status is observed in simulation.

## Clocks and capture format

The bench runs a 100 MHz system clock with four clocks per UART bit (25 Mbaud). The voice clock pauses on its inactive half-cycle while waiting for UART data and runs through every scheduled operation and valid tail. The 4 s, 44.1 kHz sample grid is fixed by the voice model. For accelerated playback the bench enables a BCLK half-period on each system clock, giving 50 MHz BCLK and 48 bits per stereo frame. To play the same grid at real time, the half-period enable would run at 4.2336 MHz.

The left slot carries the mono sample and the right slot carries digital zero. WS is low for left and high for right, with the next channel announced during the preceding channel's LSB. The transmitter changes SD on falling BCLK. The independent monitor samples on rising BCLK, uses the **previous** WS to classify each bit and requires exactly 24 bits per slot, MSB first. A lead bit establishes WS before the first left MSB after board reset only. Every clip stops after a right-slot LSB, which already announces the next left slot, so later clips start directly on the MSB and BCLK/WS framing is preserved across playback boundaries. A UART RESET, binding discard or new pass 1 during playback pads the frame in flight with zeros (up to 48 BCLK periods, once the half-period enable runs) before stopping. The board reset input may truncate a frame; a receiver then has to resynchronise on a WS edge. The monitor is reset with the board and never at a clip boundary. Files labelled `.s24le` contain three bytes per decoded signed word in time order. The runner compares their contents with the fixed-model stream and checks the right-channel silence. A missing capture is an error, including a missing file for a case that should release zero words.

## Fault injections

| Case | Injection | Required observation |
| --- | --- | --- |
| Framing and resync | Junk before sync, version-1 header, corrupt commit CRC, hardware reset one CRC byte short of a commit | Version/error replies match the oracle. The partial and corrupt commits leave the bank inactive. Fresh negotiation and a valid commit recover. |
| Render gate | After RESET, commit one name. Retry the negotiated HELLO after a full commit and retry RESET after the recovery commit. | The one-name commit is acknowledged while the render gate stays closed. Both retries replay their replies, preserve the full patch and allow pass 1. |
| Incomplete patch | Declare all 78 names, omit the value for `keyboard.duration`, and commit with the hash of the staged values. Try with the render gate open and again after RESET. | Both commits return `PATCH_INCOMPLETE` and preserve the bank, sound identity and render gate. |
| Noise admission | Corrupt a noise CRC during pass 1 | Error reply and zero additional accepted C8 bytes. The next valid chunk starts at offset zero. |
| Stale replay | Reuse offset zero after a 17-byte admission, then replay a retired pass-2 frame after RESET | The duplicate offset discards the active render. The stale frame cannot resume or inject bytes. |
| Pass-2 binding | Change the declared digest after a complete peak pass | Binding error and discard pulse, zero core and I2S words for that render. |
| Mid-render RESET | Reset after 1,017 bytes in pass 2 | Exactly 254 provisional core words, zero I2S words, playback length cleared. A new commit and render recover the full clip. |
| Stalled playback and RESET | Freeze BCLK partway through a clip, then send RESET over UART | No progress or completion while stalled. The emitted prefix matches the model and reset invalidates it. |
| Missing or repeated words | Remove one word from the core capture, insert one into the I2S capture, then replace one I2S word with its distinct predecessor at constant length | The normal comparator detects both count errors and the first wrong ordered sample. |
| I2S sign, shift, channel and underrun | Three asymmetric stereo frames through the same transmitter and pin monitor, repeated, underrun on the second RAM word, recovered, aborted mid-slot and restarted, without resetting the monitor. | Every complete clip decodes to its six exact slots. The underrun stops after one frame, latches the error and keeps completion low. The aborted frame drains with zeros. |
| Response-queue collision | Send `RESET` immediately behind a 351-byte `NOISE_STREAM` so its header lands on the final byte handshake | Both `ERR_BUSY` for the reset and the chunk `ACK` arrive. The bench requires the collision to have occurred. |
| Fresh repeat | Trigger a complete new pair of passes for the committed patch and noise | Both complete core and left-channel captures equal the entire fixed stream, including the final word. |

The underrun and asymmetric stereo pattern use a three-frame transmitter. Every UART render uses the product pass length, including the explicitly interrupted passes.
