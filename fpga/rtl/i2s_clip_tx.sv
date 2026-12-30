`timescale 1ns/1ps
// Master, two 24-bit slots. half_tick is a synchronous clock enable.
// Start with one WS lead bit; change SD on falling BCLK. Latch complete
// stereo frames so a stalled clock never advances the playback address.
// BCLK/WS framing outlives a clip: every stop lands after a right-slot LSB,
// which has already announced "left", so only the first clip after rst sends a
// lead bit. abort drops the clip and pads the frame in flight with zeros
// (stopping=1). Only rst, the board reset, may truncate a frame.
module i2s_clip_tx #(parameter integer FRAMES = 176400) (
    input wire clk, rst, abort, start, half_tick,
    output reg [$clog2(FRAMES+1)-1:0] read_index,
    input wire word_valid,
    input wire [23:0] left, right,
    output reg bclk, ws, sd, playing, stopping, complete, underrun
);
    localparam integer AW = $clog2(FRAMES+1);
    localparam [AW-1:0] FRAME_COUNT = AW'(FRAMES);
    reg [47:0] frame;
    reg [5:0] bit_index;
    reg lead, announced; // announced: the receiver expects a left MSB next
    always @(posedge clk) begin
        if (rst) begin
            read_index <= 0;
            bclk <= 0;
            ws <= 1;
            sd <= 0;
            playing <= 0;
            complete <= 0;
            underrun <= 0;
            stopping <= 0;
            announced <= 0;
        end else begin
          if (!playing && start && !abort && !complete && !underrun) begin
            if (!word_valid)
                underrun <= 1;
            else begin
                frame <= {left, right};
                read_index <= 1;
                ws <= 0;
                bit_index <= 0;
                lead <= !announced;
                sd <= announced && left[23];
                playing <= 1;
                stopping <= 0;
            end
        end else if (playing && half_tick) begin
            bclk <= !bclk;
            if (bclk) begin // falling edge; prepare the next rising-edge sample
                if (lead) begin
                    sd <= frame[47];
                    lead <= 0;
                end else if (bit_index == 47) begin
                    if (abort || stopping || read_index == FRAME_COUNT || !word_valid) begin
                        playing <= 0;
                        stopping <= 0;
                        announced <= 1;
                        complete <= !stopping && read_index == FRAME_COUNT;
                        underrun <= !stopping && read_index != FRAME_COUNT;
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
          if (abort) begin // wins over the assignments above
              // SD only moves on a falling edge; zero the bit driven there.
              if (playing && half_tick && bclk)
                  sd <= 0;
              read_index <= 0;
              complete <= 0;
              underrun <= 0;
              // An abort on the last falling edge ends the clip right there.
              if (playing && !(half_tick && bclk && !lead && bit_index == 47)) begin
                  stopping <= 1;
                  frame <= 0;
              end
          end
        end
    end
endmodule
