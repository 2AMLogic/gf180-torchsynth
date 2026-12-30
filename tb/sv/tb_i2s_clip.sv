`timescale 1ns/1ps
module tb_i2s_clip;
    reg clk = 0, rst, start = 0;
    always #5 clk = !clk;
    wire [1:0] addr;
    wire bclk, ws, sd, playing, complete, underrun;
    reg inject = 0;
    reg [23:0] left [0:2], right [0:2];
    i2s_clip_tx #(.FRAMES(3)) player (
        .clk, .rst, .start, .half_tick(1'b1), .read_index(addr),
        .word_valid(addr < 3 && !(inject && addr == 1)),
        .left(left[addr]), .right(right[addr]), .bclk, .ws, .sd,
        .playing, .complete, .underrun
    );
    wire valid, right_slot;
    wire [23:0] word_value;
    i2s_slot_monitor monitor (.reset(rst), .bclk, .ws, .sd, .word_valid(valid),
                              .right_slot, .word_value);
    integer slots, fd;
    always @(posedge bclk)
        if (valid) begin
            if (right_slot !== slots[0] ||
                word_value !== (right_slot ? right[slots/2] : left[slots/2]))
                $fatal(1, "unexpected channel/word at I2S slot %0d", slots);
            $fdisplay(fd, "%0d %06x", right_slot, word_value);
            slots++;
        end
    task begin_clip;
        begin
            @(negedge clk);
            rst = 1;
            slots = 0;
            @(negedge clk);
            rst = 0;
            start = 1;
            @(negedge clk);
            start = 0;
        end
    endtask
    initial begin
        fd = $fopen("pattern.txt", "w");
        if (!fd) $fatal(1, "cannot open pattern capture");
        left[0] = 24'h800001; right[0] = 24'h400002;
        left[1] = 24'h7fffff; right[1] = 24'hffffff;
        left[2] = 24'h012345; right[2] = 24'hfedcba;
        begin_clip;
        repeat (310) @(negedge clk);
        if (slots != 6 || complete !== 1 || playing !== 0 || underrun !== 0)
            $fatal(1, "directed pattern incomplete");
        inject = 1;
        begin_clip;
        repeat (310) @(negedge clk);
        if (slots != 2 || complete !== 0 || playing !== 0 || underrun !== 1)
            $fatal(1, "underrun published a truncated clip");
        $fdisplay(fd, "UNDERRUN %0d %0d %0d", slots, complete, underrun);
        $fclose(fd);
        $finish;
    end
endmodule
