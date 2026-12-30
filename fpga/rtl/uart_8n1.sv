`timescale 1ns/1ps
// One start bit, eight data bits LSB first, one stop bit. A framing error
// drops the byte. The byte receiver above this link owns sync and CRC.
module uart_8n1 #(parameter integer CLKS_PER_BIT = 4) (
    input wire clk, rst, rx,
    output reg rx_valid,
    output reg [7:0] rx_data,
    output wire tx, tx_ready,
    input wire tx_valid,
    input wire [7:0] tx_data
);
    localparam integer CW = $clog2(CLKS_PER_BIT);
    reg rx_meta, rx_sync;
    reg [CW-1:0] rx_wait, tx_wait;
    reg [3:0] rx_bit, tx_bits;
    reg [7:0] rx_shift;
    reg [9:0] tx_shift;

    assign tx = tx_shift[0];
    assign tx_ready = tx_bits == 0;
    always @(posedge clk) begin
        if (rst) begin
            rx_meta <= 1;
            rx_sync <= 1;
            rx_bit <= 0;
            rx_valid <= 0;
            rx_wait <= 0;
            tx_bits <= 0;
            tx_wait <= 0;
            tx_shift <= '1;
        end else begin
            rx_meta <= rx;
            rx_sync <= rx_meta;
            rx_valid <= 0;
            if (rx_bit == 0) begin
                if (!rx_sync) begin
                    rx_wait <= CW'(CLKS_PER_BIT / 2 - 1);
                    rx_bit <= 1;
                end
            end else if (rx_wait != 0)
                rx_wait <= rx_wait - 1'b1;
            else begin
                rx_wait <= CW'(CLKS_PER_BIT - 1);
                case (rx_bit)
                    1: rx_bit <= rx_sync ? 0 : 2; // verify start at its center
                    10: begin
                        rx_valid <= rx_sync;
                        rx_data <= rx_shift;
                        rx_bit <= 0;
                    end
                    default: begin
                        rx_shift <= {rx_sync, rx_shift[7:1]};
                        rx_bit <= rx_bit + 1'b1;
                    end
                endcase
            end

            if (tx_ready) begin
                if (tx_valid) begin
                    tx_shift <= {1'b1, tx_data, 1'b0};
                    tx_bits <= 10;
                    tx_wait <= CW'(CLKS_PER_BIT - 1);
                end
            end else if (tx_wait == 0) begin
                tx_shift <= {1'b1, tx_shift[9:1]};
                tx_bits <= tx_bits - 1'b1;
                tx_wait <= CW'(CLKS_PER_BIT - 1);
            end else
                tx_wait <= tx_wait - 1'b1;
        end
    end
endmodule
