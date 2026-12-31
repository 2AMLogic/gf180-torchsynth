`timescale 1ns/1ps
import gf180_rtl_constants::*;
module tb_fpgaio;
    localparam N = SCHED_SAMPLES_PER_PASS;
    localparam DIV = 4;
    bit clk, rst = 1, uart_rx = 1, half_tick = 1;
    always #5 clk = ~clk;
    wire uart_tx, bclk, ws, sd, patch_active, core_busy, core_done, complete, underrun;
    wire [1:0] session, pass_index;
    wire [10:0] tick_addr;
    wire [17:0] sample_addr;
    wire signed [23:0] sample_word;
    wire sample_valid;
    reg [575:0] envelopes [1764];
    reg [127:0] audio [N];
    reg [31:0] statics [17], bank [78], saved_bank [78];
    reg [519:0] saved_identity;
    bit saved_active;
    reg [7:0] noise [4*N];
    uart_voice_i2s #(.UART_DIV(DIV)) dut (
        .clk, .rst, .uart_rx, .uart_tx, .audio_half_tick(half_tick), .bclk, .ws, .sd,
        .patch_active, .core_busy, .core_done, .clip_complete(complete), .underrun,
        .state_out(session), .pass_index, .control_index(tick_addr), .audio_index(sample_addr),
        .envelope_shadows(envelopes[tick_addr]), .fq1(audio[sample_addr][31:0]),
        .fq2(audio[sample_addr][63:32]), .square_q(audio[sample_addr][87:64]),
        .left_q(audio[sample_addr][119:96]), .eps60({statics[1][30:0],statics[0]}),
        .partials(statics[2]), .vco_init({statics[4],statics[3]}),
        .lfo_init({statics[11],statics[5]}),
        .lfo_weights({statics[16],statics[15],statics[14],statics[13],statics[12],
                      statics[10],statics[9],statics[8],statics[7],statics[6]}),
        .sound_index(32'd0), .audio_out(sample_word), .audio_out_valid(sample_valid)
    );

    integer txfile, expected, commands, replies, status_file, noise_file;
    integer capture, left_file, right_file;
    integer renders, second_passes, pass_bytes, all_bytes, core_words, rejects;
    integer left_count, right_count, collisions;
    task automatic log_status(input string event_name);
        $fdisplay(status_file, "%s %0d %0d %0d %0d %0d %0d %0d %0d", event_name,
                 renders, second_passes, rejects, pass_bytes, core_words, left_count,
                 right_count, $time);
    endtask
    function automatic integer open_file(input string name, mode);
        open_file = $fopen(name, mode);
        if (open_file == 0) $fatal(1, "cannot open %s", name);
    endfunction
    task automatic write_word(input integer fd, input logic [23:0] word_value);
        $fwrite(fd, "%c%c%c", word_value[7:0], word_value[15:8], word_value[23:16]);
    endtask

    always @(posedge clk) begin
        if (!rst) begin
            if (dut.render_start_pass != 0) begin
                if (!patch_active) $fatal(1, "render before commit");
                pass_bytes = 0;
                if (dut.new_clip) begin
                    if (renders != 0) begin
                        $fclose(capture); $fclose(left_file); $fclose(right_file);
                    end
                    renders++;
                    capture = open_file($sformatf("core%0d.s24le", renders), "wb");
                    left_file = open_file($sformatf("left%0d.s24le", renders), "wb");
                    right_file = open_file($sformatf("right%0d.s24le", renders), "wb");
                    core_words = 0;
                    left_count = 0;
                    right_count = 0;
                end else begin
                    if (!core_busy || pass_index != 2 || core_words != 0)
                        $fatal(1, "pass 2 before a silent, complete pass 1");
                    second_passes++;
                end
            end
            if (dut.ctl_trigger)
                for (integer k = 0; k < 78; k++)
                    if (dut.bank[k] !== bank[k]) $fatal(1, "applied patch slot %0d", k);
            if (dut.noise_valid && dut.noise_ready) begin
                if (pass_bytes >= 4*N || dut.noise_data !== noise[pass_bytes])
                    $fatal(1, "C8 mismatch at byte %0d", pass_bytes);
                pass_bytes++;
                all_bytes++;
            end
            if (dut.finish_pass) begin
                if (pass_bytes != 4*N || dut.noise_bytes_accepted != 20'(4*N) ||
                    dut.samples_this_pass != 18'(N) || !core_busy)
                    $fatal(1, "incomplete core pass %0d", pass_index);
                log_status(pass_index == 1 ? "peak" : "replay");
            end
            if (sample_valid) begin
                if (!core_busy || pass_index != 2 || core_words >= N)
                    $fatal(1, "unexpected core release");
                write_word(capture, sample_word);
                core_words++;
            end
            if (dut.bind_reject) rejects++;
            // A header response and the last stream byte on the same edge.
            if (dut.receiver.stream_hold && dut.receiver.noise_valid === 0 &&
                dut.receiver.e_state == dut.receiver.E_STREAM && dut.noise_ready)
                collisions++;
            if (dut.core_error || dut.noise_error || underrun) $fatal(1, "unexpected DUT error");
        end
    end

    wire slot_valid, right_slot;
    wire [23:0] slot_word;
    // Board reset only: framing must survive every clip boundary and discard.
    i2s_slot_monitor monitor (.reset(rst), .bclk, .ws, .sd,
                              .word_valid(slot_valid), .right_slot, .word_value(slot_word));
    always @(posedge bclk) begin
        // A discarded clip's last frame drains; its words belong to no capture.
        if (!core_done && !dut.player.stopping) $fatal(1, "I2S before complete render");
        if (slot_valid && !dut.player.stopping) begin
            if (right_slot) begin
                write_word(right_file, slot_word);
                right_count++;
            end else begin
                write_word(left_file, slot_word);
                left_count++;
            end
        end
    end

    // Decode UART TX independently. Sample at bit centers, also during RX
    // (an invalid version may answer as soon as its header is on the wire).
    integer reply_count, request_no;
    always @(negedge uart_tx) begin : uart_monitor
        reg [7:0] data;
        integer want;
        repeat (DIV/2) @(negedge clk);
        if (uart_tx) $fatal(1, "bad UART start bit");
        for (integer i = 0; i < 8; i++) begin
            repeat (DIV) @(negedge clk);
            data[i] = uart_tx;
        end
        repeat (DIV) @(negedge clk);
        if (!uart_tx) $fatal(1, "bad UART stop bit");
        want = $fgetc(expected);
        $fwrite(replies, "%c", data);
        if (want != int'(unsigned'(data)))
            $fatal(1, "UART request %0d byte %0d got %02x expected %02x",
                   request_no, reply_count, data, want);
        reply_count++;
    end
    task automatic send_byte(input logic [7:0] data);
        uart_rx = 0;
        repeat (DIV) @(negedge clk);
        for (integer i = 0; i < 8; i++) begin
            uart_rx = data[i];
            repeat (DIV) @(negedge clk);
        end
        uart_rx = 1;
        repeat (DIV) @(negedge clk);
    endtask

    // INTERVAL is measured at the two admitted high CRC bytes. Pace on UART
    // frame ends, then independently check the receiver actually saw that gap.
    integer interval_clocks = 0;
    time last_tx_end, last_crc;
    always @(posedge clk)
        if (dut.receiver.frame_completing) begin
            if (interval_clocks != 0 && $time - last_crc != 10 * time'(interval_clocks))
                $fatal(1, "wrong CRC-to-CRC interval: %0t", $time - last_crc);
            last_crc = $time;
        end

    initial begin
        string op;
        bit ended;
        integer n, nr, want_session, want_active, want_bytes, v, replies_before, waited;
        commands = open_file("commands.txt", "r");
        txfile = open_file("uart_in.bin", "rb");
        expected = open_file("uart_expected.bin", "rb");
        replies = open_file("uart_capture.bin", "wb");
        status_file = open_file("status.txt", "w");
        noise_file = open_file("../noise.bin", "rb");
        if ($fread(noise, noise_file) != 4*N) $fatal(1, "wrong C8 file length");
        $fclose(noise_file);
        $readmemh("../bank.hex", bank);
        $readmemh("../static.hex", statics);
        $readmemh("../ctl.hex", envelopes);
        $readmemh("../audio.hex", audio);
        repeat (4) @(negedge clk);
        rst = 0;
        while (!ended && $fscanf(commands, "%s", op) == 1) begin
            case (op)
                "INTERVAL": begin
                    if ($fscanf(commands, "%d", interval_clocks) != 1 || interval_clocks <= 0)
                        $fatal(1, "invalid frame interval");
                end
                "BANK_WORD": begin
                    if ($fscanf(commands, "%d %d", n, v) != 2 || dut.receiver.active_bank[n] !== v)
                        $fatal(1, "active bank slot %0d expected %0d", n, v);
                end
                "F": begin
                    if ($fscanf(commands, "%d %d %d %d %d", n, nr, want_session, want_active, want_bytes) != 5)
                        $fatal(1, "short host command");
                    request_no++;
                    replies_before = reply_count;
                    if (interval_clocks != 0) begin
                        waited = interval_clocks - n * 10 * DIV - int'(($time - last_tx_end) / 10);
                        if (waited < 0) $fatal(1, "missed requested UART interval");
                        repeat (waited) @(negedge clk);
                    end
                    repeat (n) begin
                        v = $fgetc(txfile);
                        if (v < 0) $fatal(1, "short UART stimulus");
                        send_byte(v[7:0]);
                    end
                    last_tx_end = $time;
                    waited = 0;
                    while (reply_count < replies_before + nr && waited < 30000) begin
                        @(negedge clk);
                        waited++;
                    end
                    repeat (8) @(negedge clk);
                    interval_clocks = 0;
                    if (reply_count != replies_before + nr || session != want_session[1:0] ||
                        patch_active != want_active[0] || all_bytes != want_bytes)
                        $fatal(1, "request %0d replies %0d/%0d state %0d/%0d active %0d/%0d bytes %0d/%0d",
                               request_no, reply_count-replies_before, nr, session, want_session,
                               patch_active, want_active, all_bytes, want_bytes);
                end
                "HARD": begin
                    if (patch_active || core_busy || session != 2) $fatal(1, "partial commit");
                    rst = 1;
                    repeat (4) @(negedge clk);
                    rst = 0;
                end
                "PASS1": if (pass_index != 2 || !core_busy || core_words != 0 ||
                             pass_bytes != 4*N) $fatal(1, "pass 1 status");
                "COLLIDED": begin
                    if (collisions != 1) $fatal(1, "expected one enqueue collision");
                    log_status(op);
                end
                "STALE_OFFSET": begin
                    if (rejects != 1 || renders != 1 || core_busy || pass_bytes != 17 ||
                        core_words != 0 || complete) $fatal(1, "duplicate offset spliced a render");
                    log_status(op);
                end
                "STALE_CHUNK": begin
                    if (renders != 2 || rejects != 1 || pass_bytes != 0 || all_bytes != 17)
                        $fatal(1, "replayed chunk entered the fresh render");
                    log_status(op);
                end
                "REJECTED": begin
                    if (rejects != 2 || renders != 2 || second_passes != 0 || core_busy ||
                        core_done || core_words != 0 || left_count != 0 || right_count != 0 || complete)
                        $fatal(1, "stale or binding-rejected render survived");
                    log_status(op);
                end
                "SAVE_PATCH": begin
                    for (integer k = 0; k < 78; k++)
                        saved_bank[k] = dut.receiver.active_bank[k];
                    saved_identity = {dut.receiver.sound_identity_len, dut.receiver.sound_identity};
                    saved_active = patch_active;
                end
                "PATCH_UNCHANGED": begin
                    for (integer k = 0; k < 78; k++)
                        if (dut.receiver.active_bank[k] !== saved_bank[k])
                            $fatal(1, "incomplete commit changed patch slot %0d", k);
                    if ({dut.receiver.sound_identity_len, dut.receiver.sound_identity} !== saved_identity ||
                        patch_active !== saved_active)
                        $fatal(1, "incomplete commit changed patch identity or render gate");
                    log_status(op);
                end
                "STALL": begin
                    repeat (800) @(negedge clk);
                    if (!core_done || core_words != N || right_count < 2 || right_count >= N)
                        $fatal(1, "did not reach partial playback");
                    half_tick = 0;
                    v = right_count;
                    repeat (1000) @(negedge clk);
                    if (right_count != v || complete) $fatal(1, "stalled clock completed playback");
                    log_status(op);
                end
                "DISCARDED": begin
                    if (renders != 1 || second_passes != 1 || dut.captured != 0 || core_done ||
                        core_busy || complete || (dut.player.playing && !dut.player.stopping))
                        $fatal(1, "stale playback");
                    half_tick = 1;
                    log_status(op);
                end
                "PARTIAL": begin
                    if (!core_busy || pass_index != 2 || core_words != 1017/4 ||
                        core_done || left_count != 0 || right_count != 0)
                        $fatal(1, "expected a partial second pass");
                    log_status(op);
                end
                "RESET_PARTIAL": begin
                    if (renders != 2 || second_passes != 2 || core_busy || core_done ||
                        complete || dut.captured != 0 || dut.player.playing)
                        $fatal(1, "reset failed to invalidate the partial second pass");
                    log_status(op);
                end
                "COMPLETE": begin
                    waited = 0;
                    while (!complete && waited < 100*N) begin
                        @(negedge clk);
                        waited++;
                    end
                    if (!complete || !core_done || core_busy || core_words != N ||
                        left_count != N || right_count != N) $fatal(1, "incomplete playback");
                    log_status(op);
                end
                "END": begin
                    if ($fgetc(txfile) != -1 || $fgetc(expected) != -1)
                        $fatal(1, "unconsumed UART bytes");
                    log_status(op);
                    ended = 1;
                end
                default: $fatal(1, "unknown script command %s", op);
            endcase
        end
        if (!ended) $fatal(1, "missing END");
        $finish;
    end
endmodule
