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
default_noise = float(sim_defaults.get("p_error", 0.05))
default_attenuation = float(sim_defaults.get("attenuation_db_per_km", 0.2))

# Sidebar controls
st.sidebar.header("Simulation Controls")
n_bits = st.sidebar.slider(
    "Transmitted Qubits (N)",
    min_value=20,
    max_value=500,
    value=default_bits,
    step=10,
)
distance_km = st.sidebar.slider(
    "Fiber Distance (km)",
    min_value=0.0,
    max_value=150.0,
    value=default_distance,
    step=5.0,
)
p_error = (
    st.sidebar.slider(
        "Depolarizing Error Rate (%)",
        min_value=0.0,
        max_value=25.0,
        value=round(default_noise * 100, 1),
        step=0.5,
    )
    / 100.0
)
attenuation = st.sidebar.slider(
    "Fiber Attenuation (dB/km)",
    min_value=0.05,
    max_value=0.50,
    value=default_attenuation,
    step=0.05,
)

st.sidebar.divider()
st.sidebar.subheader("Eavesdropper (Eve)")
eve_enabled = st.sidebar.toggle("Enable Eve (Intercept-Resend)", value=False)
eavesdrop_prob = (
    st.sidebar.slider(
        "Eve Interception Probability (%)",
        min_value=0,
        max_value=100,
        value=100 if eve_enabled else 0,
        step=5,
        disabled=not eve_enabled,
    )
    / 100.0
)

qber_threshold = (
    st.sidebar.slider(
        "Abort QBER Threshold (%)",
        min_value=5.0,
        max_value=30.0,
        value=15.0,
        step=1.0,
    )
    / 100.0
)
seed_input = st.sidebar.number_input(
    "Random Seed (0 for fresh random)",
    min_value=0,
    max_value=999999,
    value=0,
    step=1,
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

# Bit-by-bit inspection table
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