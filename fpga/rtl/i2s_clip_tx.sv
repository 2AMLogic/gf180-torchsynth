`timescale 1ns/1ps
// Master, two 24-bit slots. half_tick is a synchronous clock enable.
// Start with one WS lead bit; change SD on falling BCLK. Latch complete
// stereo frames so a stalled clock never advances the playback address.
module i2s_clip_tx #(parameter integer FRAMES = 176400) (
    input wire clk, rst, start, half_tick,
    output reg [$clog2(FRAMES+1)-1:0] read_index,
    input wire word_valid,
    input wire [23:0] left, right,
    output reg bclk, ws, sd, playing, complete, underrun
);
    localparam integer AW = $clog2(FRAMES+1);
    localparam [AW-1:0] FRAME_COUNT = AW'(FRAMES);
    reg [47:0] frame;
    reg [5:0] bit_index;
    reg lead;
    always @(posedge clk) begin
        if (rst) begin
            read_index <= 0;
            bclk <= 0;
            ws <= 1;
            sd <= 0;
            playing <= 0;
            complete <= 0;
            underrun <= 0;
        end else if (!playing && start && !complete && !underrun) begin
            if (!word_valid)
                underrun <= 1;
            else begin
                frame <= {left, right};
                read_index <= 1;
                ws <= 0;
                bit_index <= 0;
                lead <= 1;
                playing <= 1;
            end
        end else if (playing && half_tick) begin
            bclk <= !bclk;
            if (bclk) begin // falling edge; prepare the next rising-edge sample
                if (lead) begin
                    sd <= frame[47];
                    lead <= 0;
                end else if (bit_index == 47) begin
                    if (read_index == FRAME_COUNT || !word_valid) begin
                        playing <= 0;
                        complete <= read_index == FRAME_COUNT;
                        underrun <= read_index != FRAME_COUNT;
                        ws <= 1;
                        sd <= 0;
                    end else begin
                        frame <= {left, right};
                        sd <= left[23];
                        read_index <= read_index + 1'b1;
                        bit_index <= 0;
                    end
                end else begin
                    bit_index <= bit_index + 1'b1;
                    sd <= frame[46 - bit_index];
                    // The next slot is announced during the preceding LSB.
                    ws <= bit_index >= 22 && bit_index < 46;
                end
            end
        end
    end
endmodule
