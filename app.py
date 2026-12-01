import csv
import io
import random
import plotly.graph_objects as go
import streamlit as st

from alice import encode_message
from analysis import analyze_qber
from bob import measure_message
from channel import apply_channel_noise
from config_loader import load_config
from eve import intercept_and_resend
from sifting import sift_keys

st.set_page_config(
    page_title="BB84 QKD Simulation Dashboard",
    layout="wide",
)

st.title("BB84 Quantum Key Distribution Dashboard")
st.caption(
    "Interactive simulation with fiber-optic attenuation, depolarizing noise, "
    "intercept-resend eavesdropping, sifting, and QBER analysis."
)

# Load defaults from config.yaml
config = load_config()
sim_defaults = config.get("simulation", {})

default_bits = int(sim_defaults.get("n_bits", 50))
default_distance = float(sim_defaults.get("distance_km", 15.0))
default_noise_pct = float(round(float(sim_defaults.get("p_error", 0.05)) * 100, 1))
default_attenuation = float(sim_defaults.get("attenuation_db_per_km", 0.2))

# Initialize session state for controls once
state_defaults = {
    "n_bits": default_bits,
    "distance_km": default_distance,
    "p_error_pct": default_noise_pct,
    "attenuation": default_attenuation,
    "eve_enabled": False,
    "eavesdrop_prob_pct": 0,
    "qber_threshold_pct": 15.0,
    "seed_input": 0,
}
for key, val in state_defaults.items():
    if key not in st.session_state:
        st.session_state[key] = val


def apply_preset(preset_name: str) -> None:
    if preset_name == "ideal":
        st.session_state.n_bits = 100
        st.session_state.distance_km = 5.0
        st.session_state.p_error_pct = 0.5
        st.session_state.attenuation = 0.20
        st.session_state.eve_enabled = False
        st.session_state.eavesdrop_prob_pct = 0
    elif preset_name == "long_haul":
        st.session_state.n_bits = 200
        st.session_state.distance_km = 80.0
        st.session_state.p_error_pct = 2.0
        st.session_state.attenuation = 0.25
        st.session_state.eve_enabled = False
        st.session_state.eavesdrop_prob_pct = 0
    elif preset_name == "noisy":
        st.session_state.n_bits = 150
        st.session_state.distance_km = 25.0
        st.session_state.p_error_pct = 12.0
        st.session_state.attenuation = 0.20
        st.session_state.eve_enabled = False
        st.session_state.eavesdrop_prob_pct = 0
    elif preset_name == "eve_attack":
        st.session_state.n_bits = 120
        st.session_state.distance_km = 15.0
        st.session_state.p_error_pct = 2.0
        st.session_state.attenuation = 0.20
        st.session_state.eve_enabled = True
        st.session_state.eavesdrop_prob_pct = 100


# Sidebar controls
st.sidebar.header("Scenario Presets")
p_col1, p_col2 = st.sidebar.columns(2)
p_col1.button("Ideal Fiber", on_click=apply_preset, args=("ideal",), width="stretch")
p_col2.button("Long-Haul Loss", on_click=apply_preset, args=("long_haul",), width="stretch")
p_col3, p_col4 = st.sidebar.columns(2)
p_col3.button("Noisy Channel", on_click=apply_preset, args=("noisy",), width="stretch")
p_col4.button("Eve Attack", on_click=apply_preset, args=("eve_attack",), width="stretch")

st.sidebar.divider()
st.sidebar.header("Simulation Controls")
n_bits = st.sidebar.slider(
    "Transmitted Qubits (N)",
    min_value=20,
    max_value=500,
    step=10,
    key="n_bits",
)
distance_km = st.sidebar.slider(
    "Fiber Distance (km)",
    min_value=0.0,
    max_value=150.0,
    step=5.0,
    key="distance_km",
)
p_error_pct = st.sidebar.slider(
    "Depolarizing Error Rate (%)",
    min_value=0.0,
    max_value=25.0,
    step=0.5,
    key="p_error_pct",
)
p_error = p_error_pct / 100.0

attenuation = st.sidebar.slider(
    "Fiber Attenuation (dB/km)",
    min_value=0.05,
    max_value=0.50,
    step=0.05,
    key="attenuation",
)

st.sidebar.divider()
st.sidebar.subheader("Eavesdropper (Eve)")
eve_enabled = st.sidebar.toggle("Enable Eve (Intercept-Resend)", key="eve_enabled")
eavesdrop_prob_pct = st.sidebar.slider(
    "Eve Interception Probability (%)",
    min_value=0,
    max_value=100,
    step=5,
    disabled=not eve_enabled,
    key="eavesdrop_prob_pct",
)
eavesdrop_prob = (eavesdrop_prob_pct / 100.0) if eve_enabled else 0.0

qber_threshold_pct = st.sidebar.slider(
    "Abort QBER Threshold (%)",
    min_value=5.0,
    max_value=30.0,
    step=1.0,
    key="qber_threshold_pct",
)
qber_threshold = qber_threshold_pct / 100.0

seed_input = st.sidebar.number_input(
    "Random Seed (0 for fresh random)",
    min_value=0,
    max_value=999999,
    step=1,
    key="seed_input",
)
st.sidebar.button("Re-run Simulation", type="primary", width="stretch")

if seed_input != 0:
    random.seed(int(seed_input))

# Run BB84 pipeline
alice_bits = [random.randint(0, 1) for _ in range(n_bits)]
alice_bases = [random.choice(["Z", "X"]) for _ in range(n_bits)]
alice_circuits = encode_message(alice_bits, alice_bases)

surviving_circuits, transmission_status, noise_model = apply_channel_noise(
    alice_circuits,
    p_error=p_error,
    distance_km=distance_km,
    attenuation_db_per_km=attenuation,
)

if eve_enabled and eavesdrop_prob > 0:
    channel_circuits, eve_bases, eve_bits = intercept_and_resend(
        surviving_circuits,
        transmission_status,
        eavesdrop_prob=eavesdrop_prob,
    )
else:
    channel_circuits = surviving_circuits
    eve_bases = [None] * n_bits
    eve_bits = [None] * n_bits

bob_bases, bob_results = measure_message(
    channel_circuits,
    transmission_status,
    noise_model=noise_model,
)

sifted_alice, sifted_bob, matched_indices = sift_keys(
    alice_bits, alice_bases, bob_bases, bob_results
)

report = analyze_qber(sifted_alice, sifted_bob, qber_threshold=qber_threshold)

# Security banner
if report["eavesdropping_suspected"]:
    st.error(
        f"Security Alert: QBER is {report['qber'] * 100:.2f}% "
        f"(above {qber_threshold * 100:.1f}% threshold). Key exchange aborted."
    )
else:
    st.success(
        f"Channel Within Threshold: QBER is {report['qber'] * 100:.2f}% "
        f"(below {qber_threshold * 100:.1f}% threshold). Key established."
    )

# Top-level KPIs
col1, col2, col3, col4, col5 = st.columns(5)
survived_count = sum(transmission_status)
survival_pct = (survived_count / n_bits) * 100 if n_bits else 0.0

col1.metric("Survived Fiber", f"{survived_count}/{n_bits}", f"{survival_pct:.1f}%")
col2.metric("Sifted Key Bits", f"{report['sifted_length']}")
col3.metric("Bit Mismatches", f"{report['mismatches']}")
col4.metric("Measured QBER", f"{report['qber'] * 100:.2f}%")
col5.metric("Eve Suspected", "Yes" if report["eavesdropping_suspected"] else "No")

key_display = "".join(map(str, report["final_key"])) if report["final_key"] else "[ABORTED]"
st.code(f"Final Shared Key: {key_display}", language="text")

# Visual analytics: Survival curve & Pipeline funnel
left_chart, right_chart = st.columns(2)

with left_chart:
    distances = list(range(0, 155, 5))
    survival_curve = [10 ** (- (attenuation * d) / 10.0) * 100 for d in distances]

    fig_loss = go.Figure()
    fig_loss.add_trace(
        go.Scatter(
            x=distances,
            y=survival_curve,
            mode="lines",
            name="Photon Survival (%)",
        )
    )
    fig_loss.add_vline(
        x=distance_km,
        line_dash="dash",
        annotation_text=f"Current: {distance_km:.0f} km",
    )
    fig_loss.update_layout(
        title=f"Fiber Survival Curve ({attenuation:.2f} dB/km)",
        xaxis_title="Distance (km)",
        yaxis_title="Survival Probability (%)",
        yaxis_range=[0, 105],
        height=340,
    )
    st.plotly_chart(fig_loss, width="stretch")

with right_chart:
    stages = ["Sent", "Survived Fiber", "Matching Bases", "Safe Key Bits"]
    counts = [
        n_bits,
        survived_count,
        report["sifted_length"],
        len(report["final_key"]),
    ]

    fig_funnel = go.Figure(
        go.Bar(
            x=stages,
            y=counts,
            text=counts,
            textposition="auto",
        )
    )
    fig_funnel.update_layout(
        title="Key Bit Reduction Across Protocol Stages",
        xaxis_title="Protocol Stage",
        yaxis_title="Number of Qubits / Bits",
        height=340,
    )
    st.plotly_chart(fig_funnel, width="stretch")

# Bit-by-bit inspection table + CSV export
with st.expander("Inspect Bit-by-Bit Transmission Log", expanded=False):
    matched_set = set(matched_indices)
    rows = []
    for i in range(n_bits):
        survived = transmission_status[i]
        basis_match = alice_bases[i] == bob_bases[i]
        in_sifted = i in matched_set
        bit_mismatch = in_sifted and (alice_bits[i] != bob_results[i])

        rows.append(
            {
                "Index": int(i),
                "Alice Bit": str(alice_bits[i]),
                "Alice Basis": str(alice_bases[i]),
                "Survived": "Yes" if survived else "No",
                "Eve Basis": str(eve_bases[i]) if eve_bases[i] is not None else "-",
                "Eve Bit": str(eve_bits[i]) if eve_bits[i] is not None else "-",
                "Bob Basis": str(bob_bases[i]),
                "Bob Bit": str(bob_results[i]) if bob_results[i] is not None else "-",
                "Basis Match": "Yes" if basis_match else "No",
                "Sifted": "Yes" if in_sifted else "No",
                "Mismatch": "Yes" if bit_mismatch else "No",
            }
        )

    st.dataframe(rows, width="stretch", hide_index=True)

    csv_buffer = io.StringIO()
    if rows:
        writer = csv.DictWriter(csv_buffer, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    st.download_button(
        label="Download Bit-by-Bit Log (CSV)",
        data=csv_buffer.getvalue(),
        file_name=f"bb84_log_{int(distance_km)}km_eve_{int(eve_enabled)}.csv",
        mime="text/csv",
    )