// One silicon strip: pedestal, hit finding, amplitude, time, buffering and loss accounting.
//
// Life of a hit, with m the sample index seen by the state machine:
//   IDLE  a sample at or above `thr` whose predecessor was below it triggers at t = m.
//   WIN   the next WIN samples belong to the hit: peak search and constant-fraction search.
//   TAIL  the hit is measured, but the channel stays busy until the signal drops below `thr_lo`.
// Dead time is therefore WIN samples plus the tail, and every clock in which a trigger would have been
// accepted is counted in a histogram over the beam's spin pattern.
//
// TMODE: 0 leading edge only, 1 constant fraction only, 2 both (used to compare them on identical data).
`default_nettype none
module strip_channel #(
    parameter ADC_W = 12,
    parameter TS_W  = 32,
    parameter WIN   = 10,      // samples after the trigger that belong to the hit
    parameter CFD_D = 3,       // constant-fraction delay, samples
    parameter PRE   = 4,       // how far before the trigger the constant-fraction search starts
    parameter FIFO_AW = 4,
    parameter TMODE = 2,
    parameter REC_W = TS_W + ADC_W + 11 + 11 + 3
) (
    input  wire              clk,
    input  wire              rst,
    input  wire [ADC_W-1:0]  adc,
    // Already delayed to match the state machine's sample index.
    input  wire              run_m,
    input  wire [TS_W-1:0]   ts_m,
    input  wire [5:0]        phase_m,
    // Static configuration.
    input  wire [ADC_W-1:0]  gate_thr, thr, thr_lo, amp_min, cfd_arm, pu_delta,
    // To the merger.
    input  wire              pop,
    output wire [REC_W-1:0]  rec,
    output wire              rec_empty,
    // Monitoring: counter `mon_sel`, or bin `mon_addr` of a histogram.
    input  wire [2:0]        mon_sel,     // 0 trig 1 supp 2 drop 3 push 4 tail 5 live[] 6 drop[]
    input  wire [5:0]        mon_addr,
    output reg  [31:0]       mon_data,
    output wire              busy,
    output wire              relocking
);
    reg  [31:0] n_trig, n_supp, n_drop, n_push, n_tail;
    wire [31:0] mon_live, mon_drop;

    localparam SW = ADC_W + 1;       // signed sample
    localparam YW = ADC_W + 3;       // signed s[n] - 2 s[n-D]
    localparam IDLE = 2'd0, INWIN = 2'd1, TAIL = 2'd2;

    // ---- pedestal ---------------------------------------------------------------------------------
    wire signed [SW-1:0] s_now;
    wire                 sat_now;
    baseline #(.ADC_W(ADC_W)) u_base (
        .clk(clk), .rst(rst), .adc(adc), .gate_thr(gate_thr),
        .s(s_now), .sat(sat_now), .relocking(relocking));

    // ---- per-sample comparisons, registered so the state machine only sees flags ------------------
    reg signed [SW-1:0] s, s_prev;
    reg signed [SW:0]   s_hi, s_lo;              // s + pu_delta and s - pu_delta
    reg                 rise, above, above_prev, below_lo, sat;
    always @(posedge clk) begin
        if (rst) begin
            s <= 0; s_prev <= 0; rise <= 0; above <= 0; above_prev <= 0; below_lo <= 1; sat <= 0;
            s_hi <= 0; s_lo <= 0;
        end else begin
            s          <= s_now;
            s_prev     <= s;
            s_hi       <= s_now + $signed({2'b0, pu_delta});
            s_lo       <= s_now - $signed({2'b0, pu_delta});
            above      <= s_now >= $signed({1'b0, thr});
            rise       <= (s_now >= $signed({1'b0, thr})) && !above;
            above_prev <= above;
            below_lo   <= s_now <  $signed({1'b0, thr_lo});
            sat        <= sat_now;
        end
    end

    // ---- state machine ----------------------------------------------------------------------------
    reg [1:0] state;
    reg [3:0] cnt;
    wire can_trigger = (state == IDLE) && run_m && !above_prev;
    wire trig        = (state == IDLE) && run_m && rise;
    wire win_last    = (state == INWIN) && (cnt == WIN - 1);
    assign busy      = (state != IDLE);

    reg [TS_W-1:0]        t_trig;
    reg [5:0]             ph_trig;
    reg signed [SW-1:0]   peak, le_a, le_b;
    reg                   hit_sat, hit_pu;

    // Second particle on top of the first: the signal has fallen by pu_delta from a local maximum and
    // then climbed by pu_delta from the valley after it.
    reg                   falling;
    reg signed [SW-1:0]   ext;                  // running maximum while rising, minimum while falling
    wire                  turn_down = !falling && (s_hi <= ext);
    wire                  turn_up   =  falling && (s_lo >= ext);
    wire                  second    = busy && turn_up;
    // Registered before they fan out to flags and 32-bit counters, which therefore lag by one clock.
    reg                   ev_trig, ev_win, ev_tail;

    always @(posedge clk) begin
        if (rst) begin
            state <= IDLE; cnt <= 0; t_trig <= 0; ph_trig <= 0; peak <= 0; le_a <= 0; le_b <= 0;
            hit_sat <= 0; hit_pu <= 0; falling <= 0; ext <= 0; n_trig <= 0; n_tail <= 0;
            ev_trig <= 0; ev_win <= 0; ev_tail <= 0;
        end else begin
            ev_trig <= trig;
            ev_win  <= second && (state == INWIN);
            ev_tail <= second && (state == TAIL);
            if (ev_trig) n_trig <= n_trig + 1'b1;
            if (ev_tail) n_tail <= n_tail + 1'b1;
            if (ev_win)  hit_pu <= 1'b1;
            if (trig) begin
                state <= INWIN; cnt <= 0;
                t_trig <= ts_m; ph_trig <= phase_m;
                peak <= s; le_a <= s_prev; le_b <= s;
                hit_sat <= sat; hit_pu <= 0; falling <= 0; ext <= s;
            end
            if (state == INWIN) begin
                cnt <= cnt + 1'b1;
                if (s > peak) peak <= s;
                hit_sat <= hit_sat | sat;
                if (win_last) state <= TAIL;
            end
            if (state == TAIL) begin
                if (below_lo) state <= IDLE;
            end
            if (busy) begin
                if (turn_down || turn_up) begin
                    falling <= !falling;
                    ext     <= s;
                end else if (falling ? (s < ext) : (s > ext)) ext <= s;
            end
        end
    end

    // ---- result capture and time ------------------------------------------------------------------
    reg                  fin, fin_d;            // the window's last sample has been absorbed
    reg  [ADC_W-1:0]     r_amp;
    reg                  r_sat, r_pu;
    reg  [TS_W-1:0]      r_t;
    reg  [5:0]           r_ph;
    always @(posedge clk) begin
        fin   <= win_last && !rst;
        fin_d <= fin;
        if (fin) begin
            r_amp <= peak[ADC_W-1:0]; r_sat <= hit_sat; r_t <= t_trig; r_ph <= ph_trig;
        end
        if (fin_d) r_pu <= hit_pu;              // one clock later than the rest, see ev_win
    end

    wire le_done, cf_done;
    wire signed [10:0] le_off, cf_off;
    wire               cf_ok;

    generate
    if (TMODE != 1) begin : g_le
        // Threshold crossing between the sample before the trigger and the trigger itself.
        wire [5:0] q;
        wire signed [SW:0] num = $signed({1'b0, thr}) - le_a;
        wire signed [SW:0] den = le_b - le_a;
        frac_div #(.W(SW+1)) u_div (.clk(clk), .rst(rst), .start(fin), .num(num), .den(den),
                                    .q(q), .done(le_done));
        assign le_off = $signed({5'b0, q}) - 11'sd32;
    end else begin : g_nole
        assign le_off = 0;
        assign le_done = 0;
    end

    if (TMODE != 0) begin : g_cf
        // y[n] = s[n] - 2 s[n-D] is positive on the early part of the edge and changes sign when the
        // pulse has doubled in D samples, whatever its height. The search runs on y delayed by PRE so
        // that it can start before the trigger: small pulses cross the threshold late.
        reg signed [SW-1:0] sd [1:CFD_D];
        reg signed [YW-1:0] y  [0:PRE];
        reg                 armed, found, arm_c;
        reg signed [YW-1:0] y0, y1;
        reg signed [5:0]    j, jf;              // sample index relative to the trigger
        integer i;
        always @(posedge clk) begin
            if (rst) begin
                for (i = 1; i <= CFD_D; i = i + 1) sd[i] <= 0;
                for (i = 0; i <= PRE;   i = i + 1) y[i]  <= 0;
                arm_c <= 0;
            end else begin
                sd[1] <= s_now;
                for (i = 2; i <= CFD_D; i = i + 1) sd[i] <= sd[i-1];
                y[0] <= s_now - (sd[CFD_D] <<< 1);
                for (i = 1; i <= PRE; i = i + 1) y[i] <= y[i-1];
                arm_c <= y[PRE-1] >= $signed({3'b0, cfd_arm});   // describes y[PRE] next clock
            end
        end
        // Last value seen at the previous index, so a crossing is y_prev > 0 >= y_cur.
        reg signed [YW-1:0] y_prev;
        wire crossing = armed && !found && (y_prev > 0) && (y[PRE] <= 0);
        always @(posedge clk) begin
            y_prev <= y[PRE];
            if (rst) begin
                armed <= 0; found <= 0; y0 <= 0; y1 <= 0; j <= 0; jf <= 0;
            end else if (trig) begin
                armed <= arm_c; found <= 0; j <= 1 - PRE;
            end else if (state == INWIN) begin
                j <= j + 1'b1;
                armed <= armed | arm_c;
                if (crossing) begin
                    found <= 1; y0 <= y_prev; y1 <= y[PRE]; jf <= j;
                end
            end
        end
        wire [5:0] q;
        // With no crossing divide 0/1; the record then says cf_ok = 0.
        wire [YW-1:0] num = found ? y0 : {YW{1'b0}};
        wire [YW-1:0] den = found ? (y0 - y1) : {{(YW-1){1'b0}}, 1'b1};
        reg ok_r; reg signed [5:0] jr;
        always @(posedge clk) if (fin) begin ok_r <= found; jr <= jf; end
        frac_div #(.W(YW)) u_div (.clk(clk), .rst(rst), .start(fin), .num(num), .den(den),
                                  .q(q), .done(cf_done));
        wire signed [10:0] whole = {jr, 5'b0};
        assign cf_off = ok_r ? (whole - 11'sd32 + $signed({5'b0, q})) : 11'sd0;
        assign cf_ok  = ok_r;
    end else begin : g_nocf
        assign cf_off = 0; assign cf_done = 0; assign cf_ok = 0;
    end
    endgenerate

    // ---- dispose of the hit: suppressed, refused or buffered, and always counted ------------------
    wire fin_hit  = (TMODE == 0) ? le_done : cf_done;
    reg  keep;                                   // settled long before the divider is done
    always @(posedge clk) keep <= r_amp >= amp_min;
    wire push     = fin_hit && keep;
    wire refused;
    wire [FIFO_AW:0] level;
    hit_fifo #(.W(REC_W), .AW(FIFO_AW)) u_fifo (
        .clk(clk), .rst(rst), .push(push),
        .din({r_t, r_amp, le_off, cf_off, cf_ok, r_sat, r_pu}),
        .refused(refused), .pop(pop), .dout(rec), .empty(rec_empty), .level(level));

    reg ev_supp, ev_drop, ev_push;
    always @(posedge clk) begin
        ev_supp <= !rst && fin_hit && !keep;
        ev_drop <= !rst && refused;
        ev_push <= !rst && push && !refused;
        if (rst) begin
            n_supp <= 0; n_drop <= 0; n_push <= 0;
        end else begin
            if (ev_supp) n_supp <= n_supp + 1'b1;
            if (ev_drop) n_drop <= n_drop + 1'b1;
            if (ev_push) n_push <= n_push + 1'b1;
        end
    end

    phase_hist u_live (.clk(clk), .rst(rst), .inc(can_trigger), .phase(phase_m),
                       .raddr(mon_addr), .rdata(mon_live));
    phase_hist u_drop (.clk(clk), .rst(rst), .inc(ev_drop), .phase(r_ph),
                       .raddr(mon_addr), .rdata(mon_drop));

    always @(posedge clk)
        case (mon_sel)
            3'd0: mon_data <= n_trig;
            3'd1: mon_data <= n_supp;
            3'd2: mon_data <= n_drop;
            3'd3: mon_data <= n_push;
            3'd4: mon_data <= n_tail;
            3'd5: mon_data <= mon_live;
            default: mon_data <= mon_drop;
        endcase
endmodule
`default_nettype wire
