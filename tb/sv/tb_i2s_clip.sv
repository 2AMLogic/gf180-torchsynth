`timescale 1ns/1ps
module tb_i2s_clip;
    // 96 system clocks per stereo frame, plus startup and boundary edges.
    localparam FRAME_WAIT_CYCLES = 100;
    reg clk = 0, rst = 1, abort = 0, start = 0;
    always #5 clk = !clk;
    wire [1:0] addr;
    wire bclk, ws, sd, playing, complete, underrun;
    reg inject = 0;
    reg [23:0] left [0:2], right [0:2];
    i2s_clip_tx #(.FRAMES(3)) player (
        .clk, .rst, .abort, .start, .half_tick(1'b1), .read_index(addr),
        .word_valid(addr < 3 && !(inject && addr == 1)),
        .left(left[addr]), .right(right[addr]), .bclk, .ws, .sd,
        .playing, .stopping(), .complete, .underrun
    );
    wire valid, right_slot;
    wire [23:0] word_value;
    i2s_slot_monitor monitor (.reset(rst), .bclk, .ws, .sd, .word_valid(valid),
                              .right_slot, .word_value);
    integer slots, fd, drain_wait;
    bit sweeping;
    // A drained slot is some leading bits of its word, then zeros.
    function automatic bit is_prefix(input [23:0] got, input [23:0] want);
        is_prefix = 0;
        for (integer k = 0; k <= 24; k++)
            if (got === ((want >> k) << k)) is_prefix = 1;
    endfunction
    // The monitor is reset once, with the board, and then follows the wires.
    always @(posedge bclk)
        if (valid) begin
            if (right_slot !== slots[0])
                $fatal(1, "unexpected channel at I2S slot %0d", slots);
            if (!sweeping)
                $fdisplay(fd, "%0d %06x", right_slot, word_value);
            else if (!is_prefix(word_value, right_slot ? right[slots/2] : left[slots/2]))
                $fatal(1, "slot %0d emitted %06x after abort", slots, word_value);
            slots++;
        end
    task pulse_abort;
        begin
            @(negedge clk);
            abort = 1;
            @(negedge clk);
            abort = 0;
        end
    endtask
    task play(input integer cycles, input integer want_slots,
              input logic want_complete, input logic want_underrun);
        integer waited;
        begin
            slots = 0;
            start = 1;
            @(negedge clk);
            // A start during a drain waits for the frame boundary.
            waited = 0;
            while ((!playing || player.stopping) && waited < FRAME_WAIT_CYCLES) begin
                @(negedge clk);
                waited++;
            end
            if (!playing || player.stopping)
                $fatal(1, "playback did not start within %0d clocks", FRAME_WAIT_CYCLES);
            start = 0;
            repeat (cycles) @(negedge clk);
            if (slots != want_slots || complete !== want_complete || playing !== 0 ||
                underrun !== want_underrun)
                $fatal(1, "clip: %0d slots, complete %0b underrun %0b", slots, complete, underrun);
        end
    endtask
    initial begin
        fd = $fopen("pattern.txt", "w");
        if (!fd) $fatal(1, "cannot open pattern capture");
        left[0] = 24'h800001; right[0] = 24'h400002;
        left[1] = 24'h7fffff; right[1] = 24'hffffff;
        left[2] = 24'h012345; right[2] = 24'hfedcba;
        repeat (2) @(negedge clk);
        rst = 0;
        $fdisplay(fd, "FIRST");
        play(310, 6, 1, 0);
        pulse_abort;
        $fdisplay(fd, "REPEAT");
        play(310, 6, 1, 0);
        pulse_abort;
        inject = 1;
        $fdisplay(fd, "UNDERRUN");
        play(310, 2, 0, 1);
        inject = 0;
        pulse_abort;
        $fdisplay(fd, "RECOVERY");
        play(310, 6, 1, 0);
        pulse_abort;
        // Abort six bits into the first right slot; the rest drains as zeros.
        $fdisplay(fd, "ABORT");
        slots = 0;
        start = 1;
        @(negedge clk);
        start = 0;
        repeat (60) @(negedge clk);
        pulse_abort;
        $fdisplay(fd, "RESTART");
        // slots is not cleared until the drained right word has been sampled.
        drain_wait = 0;
        while (slots < 2 && drain_wait < FRAME_WAIT_CYCLES) begin
            @(negedge clk);
            drain_wait++;
        end
        if (slots != 2)
            $fatal(1, "aborted frame did not drain within %0d clocks (%0d slots)",
                   FRAME_WAIT_CYCLES, slots);
        play(310, 6, 1, 0);
        // Abort on every clock phase, frame boundaries included: only frames
        // already loaded may reach the wire, and the next clip stays framed.
        sweeping = 1;
        for (integer phase = 0; phase < 300; phase++) begin : sweep
            integer loaded;
            pulse_abort;
            slots = 0;
            start = 1;
            @(negedge clk);
            start = 0;
            repeat (phase) @(negedge clk);
            @(negedge clk);
            loaded = addr; // frames loaded before the edge that samples abort
            abort = 1;
            @(negedge clk);
            abort = 0;
            repeat (200) @(negedge clk);
            if (playing !== 0 || slots != 2*loaded)
                $fatal(1, "abort phase %0d: %0d slots for %0d frames", phase, slots, loaded);
        end
        $fclose(fd);
        $finish;
    end
endmodule
