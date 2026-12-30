`timescale 1ns/1ps
module tb_i2s_clip;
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
    integer slots, fd;
    // The monitor is reset once, with the board, and then follows the wires.
    always @(posedge bclk)
        if (valid) begin
            if (right_slot !== slots[0])
                $fatal(1, "unexpected channel at I2S slot %0d", slots);
            $fdisplay(fd, "%0d %06x", right_slot, word_value);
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
        begin
            slots = 0;
            start = 1;
            @(negedge clk);
            // A start during a drain waits for the frame boundary.
            while (!playing || player.stopping) @(negedge clk);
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
        wait (slots == 2);
        play(310, 6, 1, 0);
        $fclose(fd);
        $finish;
    end
endmodule
