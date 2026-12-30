`timescale 1ns/1ps
import gf180_rtl_constants::*;

// Source-RTL integration. Host shadow inputs have the same numerical
// meaning as one_shot_voice_top. The wrapper supplies its entire schedule.
module uart_voice_i2s #(parameter integer UART_DIV = 4) (
    input wire clk, rst, uart_rx, audio_half_tick,
    output wire uart_tx, bclk, ws, sd,
    output wire patch_active, core_busy, core_done, clip_complete, underrun,
    output wire [1:0] state_out, pass_index,
    output reg [10:0] control_index,
    output reg [17:0] audio_index,
    input wire [32*18-1:0] envelope_shadows,
    input wire [31:0] fq1, fq2,
    input wire [23:0] square_q, left_q,
    input wire [62:0] eps60,
    input wire [63:0] vco_init, lfo_init,
    input wire [319:0] lfo_weights,
    input wire [31:0] partials, sound_index,
    output wire signed [23:0] audio_out,
    output wire audio_out_valid
);
    localparam [17:0] SAMPLE_COUNT = 18'(SCHED_SAMPLES_PER_PASS);
    wire cmd_valid, rsp_valid, rsp_ready;
    wire [7:0] cmd_byte, rsp_byte;
    uart_8n1 #(.CLKS_PER_BIT(UART_DIV)) uart (
        .clk, .rst, .rx(uart_rx), .tx(uart_tx), .rx_valid(cmd_valid),
        .rx_data(cmd_byte), .tx_valid(rsp_valid), .tx_data(rsp_byte), .tx_ready(rsp_ready)
    );

    wire [1:0] render_start_pass;
    wire bind_reject, noise_valid, noise_ready;
    wire [7:0] noise_data;
    reg [6:0] probe_slot;
    wire [31:0] probe_value, midi;
    wire [46:0] duration;
    patch_control #(.STREAM_NOISE(1), .TIMEOUT_CYCLES(200000)) receiver (
        .clk, .rst, .cmd_valid, .cmd_byte, .cmd_ready(), .rsp_valid, .rsp_byte, .rsp_ready,
        .state_out, .patch_active, .render_start_pass, .bind_reject,
        .noise_valid, .noise_data, .noise_ready, .kbd_midi_f0_word(midi),
        .kbd_duration_word(duration), .probe_slot, .probe_value,
        .sound_identity_len(), .sound_identity(), .idle_out()
    );
    wire discard = rst || !patch_active || bind_reject;
    wire new_clip = render_start_pass == 1;

    // Snapshot the atomic receiver bank through its canonical-name-ordered
    // read port. The table order is pinned by the negotiated inventory hash.
    reg [31:0] bank [0:77];
    typedef enum logic [3:0] {IDLE, READ_BANK, CTL_TRIGGER, CTL_ADSR, CTL_LFO,
        CTL_MATRIX, CTL_LOAD, AUDIO_TRIGGER, AUDIO_GO, WALK} phase_t;
    phase_t phase;
    wire noise_sample_valid, link_valid, core_error, noise_error;
    wire [17:0] samples_this_pass;
    wire [19:0] noise_bytes_accepted;
    wire arm = phase == AUDIO_TRIGGER;
    reg pass_two, vco_en, mix_en, finish_pass;
    assign noise_ready = phase == WALK;
    always @(posedge clk) begin
        if (discard) begin
            phase <= IDLE;
            pass_two <= 0;
            probe_slot <= 0;
            control_index <= 0;
            audio_index <= 0;
            vco_en <= 0;
            mix_en <= 0;
            finish_pass <= 0;
        end else begin
            // The C8 converter produces at most one sample in four clocks.
            // Bytes can pause anywhere, even halfway through a binary32 word.
            vco_en <= noise_sample_valid;
            mix_en <= vco_en;
            finish_pass <= link_valid && samples_this_pass == SAMPLE_COUNT - 1'b1;
            if (vco_en && audio_index < SAMPLE_COUNT - 1'b1)
                audio_index <= audio_index + 1'b1;
            if (render_start_pass != 0) begin
                pass_two <= render_start_pass == 2;
                phase <= new_clip ? READ_BANK : AUDIO_TRIGGER;
                probe_slot <= 0;
                control_index <= 0;
                audio_index <= 0;
            end else case (phase)
                READ_BANK: begin
                    bank[probe_slot] <= probe_value;
                    if (probe_slot == 77)
                        phase <= CTL_TRIGGER;
                    else
                        probe_slot <= probe_slot + 1'b1;
                end
                CTL_TRIGGER: phase <= CTL_ADSR;
                CTL_ADSR: phase <= CTL_LFO;
                CTL_LFO: phase <= CTL_MATRIX;
                CTL_MATRIX: phase <= CTL_LOAD;
                CTL_LOAD: begin
                    if (control_index == 1763)
                        phase <= AUDIO_TRIGGER;
                    else begin
                        control_index <= control_index + 1'b1;
                        phase <= CTL_ADSR;
                    end
                end
                AUDIO_TRIGGER: phase <= AUDIO_GO;
                AUDIO_GO: phase <= WALK;
                WALK: if (finish_pass) phase <= IDLE;
                default: phase <= IDLE;
            endcase
        end
    end

    // Convert committed stage seconds to Q16.30 control samples using the
    // pinned 441 Hz rate. Attack and decay share the note duration budget.
    wire [5:0][46:0] attack, decay, rel;
    wire [5:0] az, dz, rz;
    wire [6*32-1:0] sustain;
    localparam integer ENV_BASE [6] = '{0, 5, 25, 43, 20, 38};
    wire [46:0] duration_samples = duration * 441;
    for (genvar e = 0; e < 6; e++) begin : envelope
        localparam integer BASE = ENV_BASE[e];
        wire [46:0] a = {6'd0, bank[BASE+1], 9'd0};
        wire [46:0] d = {6'd0, bank[BASE+2], 9'd0};
        wire [46:0] r = {6'd0, bank[BASE+3], 9'd0};
        wire [46:0] a_cut = a < duration ? a : duration;
        wire [46:0] remaining = duration - a_cut;
        wire [46:0] d_cut = d < remaining ? d : remaining;
        assign attack[e] = a_cut * 441, decay[e] = d_cut * 441, rel[e] = r * 441;
        assign az[e] = a_cut == 0, dz[e] = d_cut == 0, rz[e] = r == 0;
        assign sustain[32*e+:32] = bank[BASE+4];
    end
    wire [127:0] depths [5];
    // Alphabetic route order within each of the four source columns.
    localparam integer ROUTE [5] = '{2, 1, 4, 3, 0};
    for (genvar r = 0; r < 5; r++) begin : route
        for (genvar s = 0; s < 4; s++) begin : source
            assign depths[r][32*s+:32] = bank[51 + 5*s + ROUTE[r]];
        end
    end
    wire ctl_trigger = phase == CTL_TRIGGER;
    wire [191:0] sh_attack, sh_decay, sh_release;
    for (genvar e = 0; e < 6; e++) begin : shadow
        assign sh_attack[e*32+:32]  = envelope_shadows[(3*e+0)*32+:32];
        assign sh_decay[e*32+:32]   = envelope_shadows[(3*e+1)*32+:32];
        assign sh_release[e*32+:32] = envelope_shadows[(3*e+2)*32+:32];
    end
    // Between UART packets the datapath can spend thousands of clocks waiting
    // for a byte. Clock through every scheduled operation and its valid tail,
    // including the idle edge that clears the per-pass noise counters.
    reg voice_clock_enable;
    always @(negedge clk)
        voice_clock_enable <= discard || (phase != IDLE && phase != WALK) ||
            noise_valid || noise_sample_valid || vco_en || mix_en || link_valid ||
            audio_out_valid || finish_pass || (phase == IDLE && noise_bytes_accepted != 0);

    one_shot_voice_top voice (
        // Diagnostic traces and operation counters are consumed by the module lanes.
        .adsr_env(), .adsr_valid(), .adsr_op_mults(), .adsr_op_narrows(), .adsr_op_shadow(),
        .adsr_op_rampdivs(), .lfo_raw(), .lfo_post(), .lfo_valid(), .lfo_op_mults(),
        .lfo_op_narrows(), .lfo_op_phases(), .lfo_op_clamps(), .mm_out(), .mm_valid(),
        .mm_op_mults(), .mm_op_adds(), .mm_op_narrows(), .mm_op_sats(), .up_word(), .up_valid(),
        .up_out_count(), .up_op_mults(), .up_op_adds(), .up_op_narrows(), .up_op_frac_words(),
        .up_op_coord_steps(), .up_op_sats(), .vco1_word(), .vco1_phase_out(), .vco1_valid(),
        .vco1_op_mults(), .vco1_op_adds(), .vco1_op_narrows(), .vco1_op_shadows(), .vco1_op_sats(),
        .vco1_op_clamps(), .vco2_m2_word(), .vco2_driven_word(), .vco2_right_q_word(),
        .vco2_word(), .vco2_valid(), .vco2_op_mults(), .vco2_op_adds(), .vco2_op_narrows(),
        .vco2_op_sats(), .noise_sample_word(), .noise_error_code(), .noise_samples_produced(),
        .noise_narrow_count(), .noise_bound_slot(), .post_vca_1(), .post_vca_2(), .post_vca_n(),
        .mix_word(), .mix_abs(), .mix_peak_word(), .mix_out_valid(), .mix_op_mults(),
        .mix_op_adds(), .mix_op_narrows(), .mix_op_sats(), .mix_op_rounds(), .mix_op_peak_cmps(),
        .mix_op_acc_faults(), .error_code(), .branch_normalized(), .peak_word(), .gain_word(),
        .op_compares(), .op_selects(), .op_recip_divs(), .op_mults(), .op_narrows(),
        .op_saturations(),
        .clk(clk && voice_clock_enable), .rst(discard), .ctl_trigger, .ctl_en_adsr(ctl_trigger || phase == CTL_ADSR),
        .ctl_en_lfo(ctl_trigger || phase == CTL_LFO), .ctl_en_mm(ctl_trigger || phase == CTL_MATRIX),
        .ctl_load(phase == CTL_LOAD), .ctl_load_index(control_index),
        .adsr_duration_q({6{duration_samples}}), .adsr_attack_q(attack),
        .adsr_decay_q(decay), .adsr_release_q(rel),
        .adsr_duration_zero({6{duration == 0}}), .adsr_attack_zero(az),
        .adsr_decay_zero(dz), .adsr_release_zero(rz), .adsr_sustain_entry(sustain),
        .adsr_eps60(eps60), .adsr_shadow_attack(sh_attack), .adsr_shadow_decay(sh_decay),
        .adsr_shadow_release(sh_release), .lfo_freq({bank[30],bank[12]}),
        .lfo_depth({bank[32],bank[14]}), .lfo_init, .lfo_weights,
        .depths_r0(depths[0]), .depths_r1(depths[1]), .depths_r2(depths[2]),
        .depths_r3(depths[3]), .depths_r4(depths[4]), .audio_trigger(arm),
        .audio_go(phase == AUDIO_GO), .up_en(noise_sample_valid), .vco_en, .mix_en,
        .midi_f0_word(midi), .vco1_tuning_word(bank[73]), .vco1_depth_word(bank[72]),
        .vco1_init_phase_word(vco_init[31:0]), .vco1_fq_word(fq1),
        .vco2_tuning_word(bank[77]), .vco2_depth_word(bank[75]), .vco2_shape_word(bank[76]),
        .vco2_partials_word(partials), .vco2_init_phase_word(vco_init[63:32]),
        .vco2_fq_word(fq2), .vco2_square_q_word(square_q), .vco2_left_q_word(left_q),
        .noise_en(noise_ready), .noise_sound_index(sound_index),
        .noise_declared_slot(sound_index[4:0]), .noise_byte_in(noise_data),
        .noise_byte_valid(noise_ready && noise_valid), .noise_sample_valid, .noise_error,
        .noise_in_done(finish_pass), .noise_bytes_accepted, .level_vco_1(bank[49][23:0]),
        .level_vco_2(bank[50][23:0]), .level_noise(bank[48][23:0]),
        .link_valid_out(link_valid), .start(arm && !pass_two), .mix_done(finish_pass),
        .audio_out, .audio_out_valid, .busy(core_busy), .done(core_done),
        .error(core_error), .pass_index, .samples_this_pass
    );

    // Offline playback memory, outside the two-pass core. Only the current
    // generation's completed second pass can publish a clip to the serializer.
    reg [23:0] clip [0:SCHED_SAMPLES_PER_PASS-1];
    reg [17:0] captured;
    wire [17:0] read_index;
    always @(posedge clk) begin
        if (discard || new_clip)
            captured <= 0;
        else if (audio_out_valid && captured < SAMPLE_COUNT) begin
            clip[captured] <= audio_out;
            captured <= captured + 1'b1;
        end
    end
    i2s_clip_tx #(.FRAMES(SCHED_SAMPLES_PER_PASS)) player (
        .clk, .rst, .abort(discard || new_clip),
        .start(core_done && !core_error && !noise_error && captured == SAMPLE_COUNT),
        .half_tick(audio_half_tick), .read_index, .word_valid(read_index < captured),
        .left(clip[read_index]), .right(24'd0), .bclk, .ws, .sd,
        .playing(), .stopping(), .complete(clip_complete), .underrun
    );
endmodule
