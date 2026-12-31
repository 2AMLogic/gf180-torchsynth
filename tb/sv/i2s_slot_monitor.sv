`timescale 1ns/1ps
// Pin-only I2S monitor. Sample word_valid, word and right_slot on rising
// BCLK. The previous edge's WS selects the channel of the current SD bit.
module i2s_slot_monitor (
    input wire reset, bclk, ws, sd,
    output wire word_valid, right_slot,
    output wire [23:0] word_value
);
    bit synced, prior_ws;
    reg [4:0] count = 0; // a reset held from time zero has no edge
    reg [22:0] head;
    assign word_valid = synced && ws != prior_ws;
    assign right_slot = prior_ws;
    assign word_value = {head, sd};
    always @(posedge bclk or posedge reset) begin
        if (reset) begin
            synced <= 0;
            count <= 0;
        end else begin
            if (!synced && ws !== 0) $fatal(1, "first I2S slot must be left");
            if (synced && (ws != prior_ws) !== (count == 23))
                $fatal(1, "WS changed at wrong bit in 24-bit slot");
            head <= {head[21:0], sd};
            if (synced)
                count <= word_valid ? 0 : count + 1'b1;
            prior_ws <= ws;
            synced <= 1;
        end
    end
endmodule
