clc; clearvars;

%% ===== System Parameters =====
f  = 433e6;    % frequency in Hz
Re = 6371e3;   % Earth radius in m
h  = 450e3;    % satellite altitude above Earth's surface in m
elevation_angles = 5:5:90; % elevation angle range in degrees

%% ===== Transmitter Parameters =====
P_t        = 20;  % transmitter power (includes HPA) in dBm
G_t        = 0;   % transmitter antenna gain in dBi
L_txsystem = 5;   % Tx losses: feeding lines, connectors, filters, HPA etc in dB

%% ===== Propagation Parameters =====
L_atm   = 1;  % atmospheric, rain, clouds, fog, ionosphere attenuation in dB
L_plrz  = 3;  % polarization mismatch in dB
L_point = 1;  % pointing losses (Tx + Rx combined) in dB

%% ===== Receiver Parameters =====
G_r        = 8;   % ground station antenna gain in dBi
G_lna_ext  = 15;  % gain of external LNA in dB
NF_lna     = 1;   % noise figure of external LNA in dB (check your LNA datasheet)
L_rxsystem = 1;   % Rx losses: cable, connectors between LNA and receiver in dB

%% ===== Receiver Sensitivity / Noise (from datasheet) =====
S_datasheet          = -136;   % receiver sensitivity in dBm (at module RF input)
B_datasheet          = 125e3;  % receiver bandwidth in Hz
SNRrequired_datasheet = -20;   % required SNR for demodulation in dB

%% ===== Antenna Temperature Model =====
T_cold = 200;   % sky temperature at zenith in K
T_hot  = 1000;  % sky temperature at horizon in K

%% ===== Data Link Parameters =====
U_bitrate     = 293e-6;  % user bitrate in Mbps (293e-6 Mbps = 293 bps)
EbNo_threshold = 7.1;    % minimum Eb/No required by receiver in dB

%% ===== Derive Receiver Module Noise Figure from Datasheet =====
% Noise power implied by datasheet: N = S - SNR_required
N_datasheet  = S_datasheet - SNRrequired_datasheet;           % noise power in dBm
NF_rx_dB     = N_datasheet + 174 - 10*log10(B_datasheet);     % receiver module NF in dB
F_rx         = 10^(NF_rx_dB/10);                               % receiver module noise factor (linear)
fprintf('Receiver module noise figure (from datasheet): %.2f dB\n', NF_rx_dB);

%% ===== Compute Cascaded System Noise Figure (Friis) =====
% Chain: Antenna → External LNA → Cable/Connectors (L_rxsystem) → Receiver Module
%
% The LNA is typically tower/mast-mounted right at the antenna.
% L_rxsystem models the cable + connector loss BETWEEN the LNA output and the receiver input.
%
% Friis formula (noise factors, linear):
%   F_system = F_lna + (F_cable - 1)/G_lna + (F_rx - 1)/(G_lna * G_cable)
%
% For a passive lossy element: F = L (the loss factor), G = 1/L

F_lna     = 10^(NF_lna/10);        % external LNA noise factor
G_lna_lin = 10^(G_lna_ext/10);     % external LNA gain (linear)
L_rx_lin  = 10^(L_rxsystem/10);    % cable/connector loss factor (linear, >1)
F_cable   = L_rx_lin;              % noise factor of passive loss = its loss factor
G_cable   = 1/L_rx_lin;            % gain of passive loss = 1/L

F_system = F_lna ...
         + (F_cable - 1) / G_lna_lin ...
         + (F_rx - 1) / (G_lna_lin * G_cable);

NF_system_dB = 10*log10(F_system);
fprintf('Cascaded system noise figure (Friis): %.2f dB\n', NF_system_dB);
fprintf('  (LNA NF=%.1f dB, Cable loss=%.1f dB, Rx NF=%.2f dB)\n\n', ...
    NF_lna, L_rxsystem, NF_rx_dB);

%% ===== Preallocate Arrays =====
LINKMARGINP_via_sensitivity = zeros(size(elevation_angles));
LINKMARGINP_via_ebno        = zeros(size(elevation_angles));
r_all          = zeros(size(elevation_angles));
L_fspl_all     = zeros(size(elevation_angles));
Ts_actual_all  = zeros(size(elevation_angles));
CNo_all        = zeros(size(elevation_angles));
EbNo_all       = zeros(size(elevation_angles));

%% ===== Main Loop Over Elevation Angles =====
for i = 1:length(elevation_angles)
    el = elevation_angles(i);
    fprintf('=== Elevation Angle: %.1f° ===\n', el);

    % --- Slant range ---
    r = sqrt((Re + h)^2 - (Re * cosd(el))^2) - Re * sind(el);

    % --- EIRP ---
    EIRP = P_t + G_t - L_txsystem;  % in dBm

    % --- Free-space path loss ---
    L_fspl = 20*log10(4*pi*r*f / 299792458);  % in dB
    L_prop = L_fspl + L_atm;                   % total propagation loss in dB

    % --- Received power at ANTENNA OUTPUT port ---
    % NOTE: G_lna_ext is NOT added here. The LNA's benefit is captured
    %       entirely through the reduced system noise temperature (Friis).
    Pr_ant = EIRP - L_prop - L_plrz - L_point + G_r;  % in dBm

    % --- Antenna temperature (elevation-dependent) ---
    T_ant = T_cold + (T_hot - T_cold) * (1 - sind(el));

    % --- System noise temperature (referred to antenna output) ---
    Tr_system = (F_system - 1) * 290;       % equivalent receiver chain noise temp in K
    Ts_actual = T_ant + Tr_system;           % total system noise temperature in K

    % =====================================================
    % METHOD 1: Link Margin via System Sensitivity
    % =====================================================
    % System sensitivity referred to the antenna port:
    %   S_system = kTB + NF_system + SNR_required
    %            = -174 + NF_system_dB + 10*log10(BW) + SNR_required
    %
    % But we also correct for actual antenna temperature vs 290 K reference:
    Ts_ref  = F_system * 290;                            % reference temp used in NF-based sensitivity
    correction = 10*log10(Ts_actual / Ts_ref);           % correction for actual sky temperature
    S_system = -174 + NF_system_dB + 10*log10(B_datasheet) + SNRrequired_datasheet + correction;

    LINKMARGINP_via_sensitivity(i) = Pr_ant - S_system;

    % =====================================================
    % METHOD 2: Link Margin via Eb/No
    % =====================================================
    C_dBW = Pr_ant - 30;                                 % carrier power in dBW

    No = 10*log10(1.380649e-23 * Ts_actual);             % noise spectral density in dBW/Hz
    CNo = C_dBW - No;                                    % C/N0 in dB-Hz

    % Eb/No = C/N0 - 10*log10(Rb)
    % U_bitrate is in Mbps, so 10*log10(Rb_bps) = 10*log10(U_bitrate) + 60
    EbNo_calculated = CNo - 10*log10(U_bitrate) - 60;   % in dB

    LINKMARGINP_via_ebno(i) = EbNo_calculated - EbNo_threshold;

    % --- Store results ---
    r_all(i)         = r;
    L_fspl_all(i)    = L_fspl;
    Ts_actual_all(i) = Ts_actual;
    CNo_all(i)       = CNo;
    EbNo_all(i)      = EbNo_calculated;

    % --- Print ---
    fprintf('  Slant range:          %.2f km\n', r/1e3);
    fprintf('  FSPL:                 %.2f dB\n', L_fspl);
    fprintf('  Pr at antenna:        %.2f dBm\n', Pr_ant);
    fprintf('  T_ant:                %.1f K\n', T_ant);
    fprintf('  Ts_system:            %.1f K\n', Ts_actual);
    fprintf('  C/N0:                 %.2f dB-Hz\n', CNo);
    fprintf('  Eb/No:                %.2f dB\n', EbNo_calculated);
    fprintf('  Margin (sensitivity): %.2f dB\n', LINKMARGINP_via_sensitivity(i));
    fprintf('  Margin (Eb/No):       %.2f dB\n', LINKMARGINP_via_ebno(i));
    fprintf('------------------------------------------\n');
end

%% ===== Results Table =====
Results = table(elevation_angles.', r_all.'/1e3, L_fspl_all.', Ts_actual_all.', ...
    CNo_all.', EbNo_all.', LINKMARGINP_via_sensitivity.', LINKMARGINP_via_ebno.', ...
    'VariableNames', {'Elevation_deg', 'SlantRange_km', 'L_fspl_dB', 'Ts_K', ...
    'CNo_dBHz', 'EbNo_dB', 'LinkMargin_Sens_dB', 'LinkMargin_EbNo_dB'});

disp(Results);

%% ===== Plot =====
figure;
plot(elevation_angles, LINKMARGINP_via_sensitivity, '-o', 'LineWidth', 1.5); hold on;
plot(elevation_angles, LINKMARGINP_via_ebno, '-s', 'LineWidth', 1.5);
yline(0, 'r--', 'LineWidth', 1, 'Label', 'Link Closure Threshold');
grid on;
xlabel('Elevation Angle (°)');
ylabel('Link Margin (dB)');
title('Link Margin vs Elevation Angle (Corrected)');
legend('Via Sensitivity', 'Via Eb/No', 'Location', 'best');
