


clear; clc; close all;


P.f_Hz          = 2.4e9;
P.altitude      = 450e3;      % [m]
P.min_elev      = 5;          % [deg]
P.gs_lat        = 28.36;
P.gs_lon        = 75.60;
P.gs_height_km  = 0.30;

P.image_MB      = 116;        % updated according to TTC-Paylod Req sheet (0.92 Gb = 116 MB)
P.pass_time     = 420;        % [s]

P.AD9364_Pmax_dBm = 7.5;


PA_choice = 'SE2576L';        % 'SE2576L' | 'SKY66294'

switch PA_choice
    case 'SE2576L'   % Skyworks SE2576L, 2400-2500 MHz, QFN16 3x3, 5 V
        PA.name      = 'Skyworks SE2576L';
        PA.f_range   = [2400e6 2500e6];
        PA.gain_dB   = 30;      % small-signal typ
        PA.P1dB_dBm  = 32;
        PA.Pin_max   = 12;      % abs max RF input
        PA.Vcc       = 5.0;
        PA.Pout_dBm  = 30;      % 2 dB below P1dB; fine for OQPSK
        PA.PAE       = 0.27;    % estimate; 650 mA @ 29 dBm (CCK) => ~24 %
        PA.PD_max_W  = NaN;     % not published: size the copper/thermal path
        PA.thetaJC   = NaN;
    case 'SKY66294'  % Skyworks SKY66294-11, 2000-2300 MHz (out of band at 2.4)
        PA.name      = 'Skyworks SKY66294-11';
        PA.f_range   = [2000e6 2300e6];
        PA.gain_dB   = 35.5;
        PA.P1dB_dBm  = 35;      % ~P3dB 36 dBm
        PA.Pin_max   = 10;
        PA.Vcc       = 5.0;
        PA.Pout_dBm  = 30;
        PA.PAE       = 0.42;
        PA.PD_max_W  = 1.4;
        PA.thetaJC   = 16.7;
end
P.T_case_C       = 60;


P.cable_loss_dB  = 0.5;
P.eff_tx         = 0.8;
P.tx_ant_S11_dB  = -15;
P.sc_point_err   = 10;        % [deg] attitude pointing error
P.G_tx_fixed_dBi = 7.3;       % patch gain when mode = 'ground'


P.D_dish         = 1;         % [m] changed from 1m to 3m
P.eff_ground     = 0.55;
P.gs_point_err   = 0.5;       % [deg]
P.T_spill_K      = 30;
P.pol_loss_dB    = 0.5;       % RHCP-RHCP; 3 dB if one end is linear


LNA_choice = 'QPL9547x2';     % 'QPL9547x2' | 'NardaSLNA40' | 'KuhneLNA'

% each row: {name, gain_dB (negative = loss), NF_dB, OP1dB_dBm}
switch LNA_choice
    case 'QPL9547x2'   % Qorvo QPL9547 x2, BPF between stages
        rx_chain = { ...
            'Feed + cable',   -0.3, 0.3,  Inf;
            'QPL9547 #1',     19.0, 0.35, 22.7;
            '2.4 GHz BPF',    -0.8, 0.8,  Inf;
            'QPL9547 #2',     19.0, 0.35, 22.7};
    case 'NardaSLNA40' % Narda-MITEQ SLNA-40-02000400-5P
        rx_chain = { ...
            'Feed + cable',   -0.3, 0.3,  Inf;
            '2.4 GHz BPF',    -0.8, 0.8,  Inf;
            'Narda SLNA-40',  40.0, 0.6,  5};
    case 'KuhneLNA'    % Kuhne KU LNA 220240 A (rated to 2400 MHz only)
        rx_chain = { ...
            'Feed + cable',   -0.3, 0.3,  Inf;
            'KU LNA 220240 A',58.0, 0.5,  19};
end
P.T_post_K       = 170;       % receiver after the chain (AD9364 Rx)

% ---- Beamwidth -----------------------------------------------------------
P.bw_cases       = [60 70];   % cases to report
P.bw_sweep       = 30:1:90;   % for the plot
P.mode           = 'tx';      % 'tx' : bw = CubeSat patch, Rx = dish
                              % 'ground' : bw = ground antenna


P.FEC            = 'ldpc_1_2';
switch P.FEC
    case 'uncoded',      P.EbN0_req = 10.5;
    case 'conv_1_2',     P.EbN0_req = 4.5;
    case 'concatenated', P.EbN0_req = 2.5;
    case {'turbo_1_2','ldpc_1_2'}, P.EbN0_req = 1.0;
end
P.impl_loss_dB   = 2;
P.margin_req_dB  = 3;         % what you call "closed"


P.availability   = 99.9;
P.pol_tilt       = 45;        % circular
P.R001_fallback  = 50;        % [mm/h] only used if P.618 maps missing


c      = physconst('LightSpeed');
k_dB   = 10*log10(physconst('Boltzmann'));
lambda = c/P.f_Hz;
P.lambda = lambda;

% --- band checks ---
if P.f_Hz < PA.f_range(1) || P.f_Hz > PA.f_range(2)
    warning('%s is rated %.0f-%.0f MHz; %.0f MHz is out of band.', ...
        PA.name, PA.f_range/1e6, P.f_Hz/1e6);
end

% --- geometry ---
Re = 6371e3;
theta_c = acosd(Re/(Re+P.altitude)*cosd(P.min_elev)) - P.min_elev;
P.slant = sqrt((Re+P.altitude)^2 + Re^2 - 2*(Re+P.altitude)*Re*cosd(theta_c));
P.L_fs  = fspl(P.slant, lambda);

% --- PA operating point ---
P_drive   = PA.Pout_dBm - PA.gain_dB;
atten_AD  = P.AD9364_Pmax_dBm - P_drive;
Pout_W    = 10^((PA.Pout_dBm-30)/10);
Pin_W     = 10^((P_drive-30)/10);
Pdc_W     = (Pout_W - Pin_W)/PA.PAE;
Pdiss_W   = Pdc_W + Pin_W - Pout_W;
Tj_C      = P.T_case_C + Pdiss_W*PA.thetaJC;
if P_drive > PA.Pin_max, warning('PA overdriven.'); end
if Pdiss_W > PA.PD_max_W, warning('PA dissipation over limit.'); end
P.Pout_dBm = PA.Pout_dBm;
P.mismatch = -10*log10(1 - 10^(P.tx_ant_S11_dB/10));


P.G_dish   = 10*log10(P.eff_ground*(pi*P.D_dish/lambda)^2);
P.HPBW_gs  = 70*lambda/P.D_dish;
P.Lpt_gs   = 12*(P.gs_point_err/P.HPBW_gs)^2;


p = 100 - P.availability;
try
    cfg = p618Config('Frequency',P.f_Hz,'ElevationAngle',P.min_elev, ...
        'Latitude',P.gs_lat,'Longitude',P.gs_lon, ...
        'GasAnnualExceedance',p,'CloudAnnualExceedance',p, ...
        'RainAnnualExceedance',p,'ScintillationAnnualExceedance',p, ...
        'TotalAnnualExceedance',p,'PolarizationTiltAngle',P.pol_tilt, ...
        'AntennaDiameter',P.D_dish,'AntennaEfficiency',P.eff_ground);
    [pl,~,T_sky] = p618PropagationLosses(cfg,'StationHeight',P.gs_height_km);
    A = [pl.Ag pl.Ac pl.Ar pl.As];  P.A_total = pl.At;
    prop_src = 'ITU-R P.618';
catch ME
    % maps: https://www.mathworks.com/supportfiles/spc/P618/ITURP618v14DigitalMaps.tar.gz
    warning('P.618 unavailable (%s). Using rainpl fallback.', ME.message);
    h_R = 5.0 - 0.075*(P.gs_lat-23) + 0.36;
    Ls  = (h_R - P.gs_height_km)/sind(P.min_elev)*1e3;
    Ar  = rainpl(Ls, P.f_Hz, P.R001_fallback, P.min_elev, P.pol_tilt, p);
    A   = [0.5 0 Ar 0];  P.A_total = sum(A);
    T_sky = 275*(1-10^(-P.A_total/10)) + 2.7*10^(-P.A_total/10);
    prop_src = 'fallback (rainpl)';
end

% --- receive chain cascade (Friis) ---
G_lin = 1; Te = 0;
for i = 1:size(rx_chain,1)
    Ti = 290*(10^(rx_chain{i,3}/10) - 1);
    Te = Te + Ti/G_lin;
    G_lin = G_lin*10^(rx_chain{i,2}/10);
end
Te          = Te + P.T_post_K/G_lin;
P.G_chain   = 10*log10(G_lin);
P.NF_casc   = 10*log10(1 + Te/290);
P.T_sys     = T_sky + P.T_spill_K + Te;
P.rx_chain  = rx_chain;


P.R_req     = P.image_MB*8e6/P.pass_time;
P.CN0_req   = P.EbN0_req + P.impl_loss_dB + 10*log10(P.R_req);
P.k_dB      = k_dB;

sep = repmat('=',1,66);
fprintf('%s\n  3U CUBESAT DOWNLINK  |  %.3f GHz  |  mode = %s\n%s\n', sep, P.f_Hz/1e9, P.mode, sep);
fprintf('  Slant range @ %2d deg elev   %8.1f km\n', P.min_elev, P.slant/1e3);
fprintf('  Free-space path loss       %8.2f dB\n', P.L_fs);
fprintf('  Propagation (%s)\n', prop_src);
fprintf('     gas / cloud / rain / scint   %.2f / %.2f / %.2f / %.2f dB\n', A);
fprintf('     total @ %.1f %% avail        %.2f dB,  T_sky %.1f K\n', P.availability, P.A_total, T_sky);
fprintf('\n  HPA: %s\n', PA.name);
fprintf('     AD9364 drive  %6.2f dBm  (%.1f dB Tx atten)\n', P_drive, atten_AD);
fprintf('     Pout          %6.2f dBm  (%.2f W), %.1f dB below P1dB\n', PA.Pout_dBm, Pout_W, PA.P1dB_dBm-PA.Pout_dBm);
fprintf('     DC / heat     %6.2f W (%.0f mA) / %.2f W', Pdc_W, Pdc_W/PA.Vcc*1e3, Pdiss_W);
if ~isnan(Tj_C), fprintf(',  Tj %.0f C', Tj_C); end
fprintf('\n\n  Rx chain: %s   ->  G %.1f dB, NF %.2f dB, T_sys %.1f K\n', LNA_choice, P.G_chain, P.NF_casc, P.T_sys);
fprintf('  Ground dish %.1f m          %8.2f dBi (HPBW %.2f deg)\n', P.D_dish, P.G_dish, P.HPBW_gs);
fprintf('\n  Required: %.3f Mbps, Eb/N0 %.1f dB (%s) -> C/N0 %.2f dBHz\n', ...
        P.R_req/1e6, P.EbN0_req, P.FEC, P.CN0_req);


rows = {'PA output (dBm)','Feeder loss (dB)','Mismatch loss (dB)', ...
        'Tx antenna gain (dBi)','EIRP (dBm)','Free-space loss (dB)', ...
        'Atmos + rain (dB)','Polarization loss (dB)','Pointing loss (dB)', ...
        'Rx antenna gain (dBi)','T_sys (dBK)','G/T (dB/K)', ...
        'C/N0 (dBHz)','C/N0 required (dBHz)','LINK MARGIN (dB)', ...
        'Max data rate (Mbps)','Rx power at antenna (dBm)'};
vals = zeros(numel(rows), numel(P.bw_cases));
for j = 1:numel(P.bw_cases)
    r = linkCalc(P.bw_cases(j), P);
    vals(:,j) = [P.Pout_dBm; -P.cable_loss_dB; -P.mismatch; r.G_tx; r.EIRP; ...
                 -P.L_fs; -P.A_total; -P.pol_loss_dB; -r.L_pt; r.G_rx; ...
                 10*log10(P.T_sys); r.GT; r.CN0; P.CN0_req; r.margin; ...
                 r.R_max/1e6; r.P_rx];
end
T = array2table(round(vals,2), 'RowNames', rows, ...
    'VariableNames', compose('BW_%ddeg', P.bw_cases));
fprintf('\n'); disp(T);


fprintf('%s\n  LINK MARGIN BY BEAMWIDTH   (need >= %.0f dB)\n%s\n', sep, P.margin_req_dB, sep);
for j = 1:numel(P.bw_cases)
    m = vals(15,j);
    if m >= P.margin_req_dB, s='CLOSES'; elseif m >= 0, s='MARGINAL'; else, s='FAILS'; end
    fprintf('  %3d deg  ->  %+6.2f dB   %-8s  (max %.2f Mbps)\n', ...
            P.bw_cases(j), m, s, vals(16,j));
end
fprintf('%s\n', sep);


P_node = vals(17,1);
for i = 1:size(rx_chain,1)
    P_node = P_node + rx_chain{i,2};
    if P_node > rx_chain{i,4} - 10
        warning('%s output within 10 dB of P1dB.', rx_chain{i,1});
    end
end


m_tx = arrayfun(@(b) linkCalc(b, setfield(P,'mode','tx')).margin,     P.bw_sweep);
m_gs = arrayfun(@(b) linkCalc(b, setfield(P,'mode','ground')).margin, P.bw_sweep);

figure('Name','Link margin vs beamwidth','Color','w','Position',[100 100 820 480]);
hold on; grid on; box on;
yl = [min([m_gs -5])-2, max(m_tx)+3];
fill([P.bw_sweep(1) P.bw_sweep(end) P.bw_sweep(end) P.bw_sweep(1)], ...
     [yl(1) yl(1) P.margin_req_dB P.margin_req_dB], [1 0.9 0.9], ...
     'EdgeColor','none','FaceAlpha',0.6,'DisplayName','Below required margin');
plot(P.bw_sweep, m_tx, 'LineWidth',2.2, 'DisplayName', ...
     sprintf('BW = CubeSat patch, Rx = %.1f m dish', P.D_dish));
plot(P.bw_sweep, m_gs, '--','LineWidth',2.2, 'DisplayName', ...
     sprintf('BW = ground antenna, Tx = %.1f dBi patch', P.G_tx_fixed_dBi));
yline(P.margin_req_dB, 'r-', sprintf('%.0f dB required', P.margin_req_dB), ...
      'LineWidth',1.2,'HandleVisibility','off','LabelHorizontalAlignment','left');
yline(0, 'k:', 'HandleVisibility','off');
for b = P.bw_cases
    for mm = {m_tx, m_gs}
        v = interp1(P.bw_sweep, mm{1}, b);
        plot(b, v, 'ko','MarkerFaceColor','k','HandleVisibility','off');
        text(b+1, v+0.8, sprintf('%d^\\circ: %+.1f dB', b, v), 'FontWeight','bold');
    end
end
ylim(yl); xlim(P.bw_sweep([1 end]));
xlabel('Half-power beamwidth (deg)'); ylabel('Link margin (dB)');
title(sprintf('%s + %s  |  %.2f GHz, %d^\\circ elev, %.2f Mbps', ...
      PA.name, LNA_choice, P.f_Hz/1e9, P.min_elev, P.R_req/1e6), 'Interpreter','tex');
legend('Location','northeast');

% --- budget waterfall for the reported cases ---
figure('Name','Budget breakdown','Color','w','Position',[150 150 820 420]);
labels = {'EIRP','FSPL','Atmos','Pol','Point','G/T','-k','C/N0 req'};
for j = 1:numel(P.bw_cases)
    subplot(1, numel(P.bw_cases), j);
    contrib = [vals(5,j)-30, vals(6,j), vals(7,j), vals(8,j), vals(9,j), ...
               vals(12,j), -P.k_dB, -P.CN0_req];
    bar(categorical(labels, labels), contrib);
    grid on;
    title(sprintf('%d^\\circ  ->  margin %+.2f dB', P.bw_cases(j), vals(15,j)));
    ylabel('dB');
end


function r = linkCalc(bw, P)
    if strcmpi(P.mode, 'tx')
        r.G_tx = 10*log10(P.eff_tx*(70*pi/bw)^2);
        r.G_rx = P.G_dish;
        r.L_pt = 12*(P.sc_point_err/bw)^2 + P.Lpt_gs;
    else
        r.G_tx = P.G_tx_fixed_dBi;
        r.G_rx = 10*log10(P.eff_ground*(70*pi/bw)^2);
        r.L_pt = 12*(P.gs_point_err/bw)^2;
    end
    r.EIRP   = P.Pout_dBm - P.cable_loss_dB - P.mismatch + r.G_tx;
    r.GT     = r.G_rx - 10*log10(P.T_sys);
    L_misc   = P.A_total + P.pol_loss_dB + r.L_pt;
    r.CN0    = (r.EIRP - 30) - P.L_fs - L_misc + r.GT - P.k_dB;
    r.margin = r.CN0 - P.CN0_req;
    r.R_max  = 10^((r.CN0 - P.EbN0_req - P.impl_loss_dB)/10);
    r.P_rx   = r.EIRP - P.L_fs - L_misc + r.G_rx;
end
