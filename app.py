import csv
import datetime
import hmac
import io
import json
import math
import random
import warnings
import plotly.graph_objects as go
import streamlit as st

import db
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

# Initialize SQLite database and load configuration early
db.init_db()
config = load_config()
sim_defaults = config.get("simulation", {})
auth_defaults = config.get("auth", {})


def get_valid_users() -> dict:
    users = {"alice": "bb84qkd", "admin": "quantum2026"}
    if isinstance(auth_defaults, dict):
        for u, p in auth_defaults.get("users", {}).items():
            users[str(u).strip().lower()] = str(p)
    try:
        if "users" in st.secrets:
            for u, p in st.secrets["users"].items():
                users[str(u).strip().lower()] = str(p)
    except Exception:
        pass
    return users


def verify_credentials(username: str, password: str) -> bool:
    clean_user = username.strip().lower()
    if not clean_user:
        return False
    if db.authenticate_operator(clean_user, password):
        return True
    users = get_valid_users()
    expected = users.get(clean_user)
    if expected is None:
        return False
    return hmac.compare_digest(password, expected)


if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "operator_name" not in st.session_state:
    st.session_state.operator_name = ""
if "sim_nonce" not in st.session_state:
    st.session_state.sim_nonce = 0


def render_login_screen() -> None:
    st.markdown(
        """
        <style>
            [data-testid="stSidebar"] { display: none; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    _, center_col, _ = st.columns([1.2, 1.6, 1.2])
    with center_col:
        st.title("BB84 QKD Operator Portal")
        st.caption(
            "Quantum Key Distribution Simulation Suite — Authenticate or register an "
            "operator account to access channel controls, QBER sweeps, and encrypted demos."
        )

        auth_tab1, auth_tab2 = st.tabs(["Sign In", "Create Account"])

        with auth_tab1:
            with st.form("login_form", clear_on_submit=False):
                username = st.text_input("Operator ID", placeholder="e.g. alice")
                password = st.text_input("Access Key", type="password", placeholder="••••••••")
                submitted = st.form_submit_button("Sign In", type="primary", width="stretch")

                if submitted:
                    if verify_credentials(username, password):
                        st.session_state.authenticated = True
                        st.session_state.operator_name = username.strip() or "Operator"
                        st.rerun()
                    else:
                        st.error("Invalid Operator ID or Access Key.")

        with auth_tab2:
            with st.form("register_form", clear_on_submit=True):
                new_username = st.text_input("New Operator ID", placeholder="e.g. bob")
                new_password = st.text_input(
                    "New Access Key (min 6 characters)",
                    type="password",
                    placeholder="••••••••",
                )
                reg_submitted = st.form_submit_button("Create Account", width="stretch")

                if reg_submitted:
                    created, message = db.register_operator(new_username, new_password)
                    if created:
                        st.success(message)
                    else:
                        st.error(message)

        st.divider()
        if st.button("Quick Demo Access (Skip Credentials)", width="stretch"):
            st.session_state.authenticated = True
            st.session_state.operator_name = "Demo Presenter"
            st.rerun()

        st.caption("Default demo credentials: `alice` / `bb84qkd` — or register a new user above.")


if not st.session_state.authenticated:
    render_login_screen()
    st.stop()


# --- Authenticated Dashboard ---
st.title("BB84 Quantum Key Distribution Dashboard")
st.caption(
    "Interactive simulation with fiber-optic attenuation, depolarizing noise, "
    "intercept-resend eavesdropping, PNS/decoy states, E91 comparison, and QBER analysis."
)


def binary_entropy(p: float) -> float:
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return -(p * math.log2(p) + (1.0 - p) * math.log2(1.0 - p))


def reconcile_blocks_binary_search(
    alice_block: list,
    bob_block: list,
) -> tuple:
    """Reconcile a single bit block using parity check + binary search on Bob's side."""
    corrected_bob = list(bob_block)
    if not alice_block:
        return corrected_bob, 0, 0

    alice_parity = sum(alice_block) & 1
    bob_parity = sum(corrected_bob) & 1
    leaked_bits = 1

    if alice_parity == bob_parity:
        return corrected_bob, leaked_bits, 0

    low = 0
    high = len(corrected_bob) - 1
    while low < high:
        mid = (low + high) // 2
        sub_alice_parity = sum(alice_block[low : mid + 1]) & 1
        sub_bob_parity = sum(corrected_bob[low : mid + 1]) & 1
        leaked_bits += 1
        if sub_alice_parity != sub_bob_parity:
            high = mid
        else:
            low = mid + 1

    corrected_bob[low] ^= 1
    return corrected_bob, leaked_bits, 1


def toeplitz_privacy_amplification(
    key_bits: list,
    target_length: int,
    seed_value: int = 0,
) -> list:
    """Compress key_bits to target_length using a binary Toeplitz hash matrix."""
    n = len(key_bits)
    m = max(0, min(target_length, n))
    if m == 0 or n == 0:
        return []
    if m == n:
        return list(key_bits)

    rng = random.Random(seed_value if seed_value != 0 else None)
    toeplitz_seed = [rng.randint(0, 1) for _ in range(m + n - 1)]

    amplified = []
    for row in range(m):
        acc = 0
        for col in range(n):
            t_bit = toeplitz_seed[(m - 1 - row) + col]
            acc ^= t_bit & key_bits[col]
        amplified.append(acc)
    return amplified


def run_error_correction_and_privacy_amplification(
    matched_indices: list,
    alice_bits: list,
    bob_results: list,
    qber: float,
    aborted: bool,
    sample_fraction: float = 0.20,
    seed_value: int = 0,
) -> dict:
    """Perform actual bit-level error reconciliation and Toeplitz privacy amplification."""
    sifted_len = len(matched_indices)
    if sifted_len <= 0:
        return {
            "sample_bits": 0,
            "raw_key_len": 0,
            "block_size": 0,
            "ec_leaked_bits": 0,
            "ec_fixed_errors": 0,
            "reconciled_match_rate": 0.0,
            "pa_compressed_bits": 0,
            "final_secret_key": [],
            "final_secret_bits": 0,
            "yield_pct": 0.0,
        }

    sample_bits = min(sifted_len, max(1, int(round(sifted_len * sample_fraction))))
    key_indices = matched_indices[sample_bits:]
    raw_len = len(key_indices)

    if aborted or raw_len == 0 or qber >= 0.25:
        return {
            "sample_bits": sample_bits,
            "raw_key_len": raw_len,
            "block_size": 0,
            "ec_leaked_bits": 0,
            "ec_fixed_errors": 0,
            "reconciled_match_rate": 0.0,
            "pa_compressed_bits": raw_len,
            "final_secret_key": [],
            "final_secret_bits": 0,
            "yield_pct": 0.0,
        }

    alice_raw = [alice_bits[idx] for idx in key_indices]
    bob_raw = [
        int(bob_results[idx]) if bob_results[idx] is not None else 0
        for idx in key_indices
    ]

    if qber > 0.0:
        block_size = max(2, min(raw_len, int(round(0.73 / qber))))
    else:
        block_size = min(raw_len, 16)

    bob_reconciled = []
    ec_leaked_bits = 0
    ec_fixed_errors = 0

    for start in range(0, raw_len, block_size):
        end = min(raw_len, start + block_size)
        rec_block, leaked, fixed = reconcile_blocks_binary_search(
            alice_raw[start:end],
            bob_raw[start:end],
        )
        bob_reconciled.extend(rec_block)
        ec_leaked_bits += leaked
        ec_fixed_errors += fixed

    h2 = binary_entropy(min(max(qber, 0.0), 0.5))
    security_margin = min(1.0, 1.15 * h2 + 0.05)
    target_secret_len = max(
        0,
        min(
            raw_len,
            int(math.floor(raw_len * (1.0 - security_margin))) - ec_leaked_bits,
        ),
    )
    pa_compressed_bits = max(0, raw_len - target_secret_len)

    final_secret_key = toeplitz_privacy_amplification(
        alice_raw,
        target_length=target_secret_len,
        seed_value=seed_value,
    )

    matches_after_ec = sum(1 for a, b in zip(alice_raw, bob_reconciled) if a == b)
    reconciled_match_rate = (matches_after_ec / raw_len) * 100.0 if raw_len else 0.0
    yield_pct = (len(final_secret_key) / sifted_len) * 100.0 if sifted_len else 0.0

    return {
        "sample_bits": sample_bits,
        "raw_key_len": raw_len,
        "block_size": block_size,
        "ec_leaked_bits": ec_leaked_bits,
        "ec_fixed_errors": ec_fixed_errors,
        "reconciled_match_rate": reconciled_match_rate,
        "pa_compressed_bits": pa_compressed_bits,
        "final_secret_key": final_secret_key,
        "final_secret_bits": len(final_secret_key),
        "yield_pct": yield_pct,
    }


def simulate_pns_and_decoy(
    mu: float,
    distance_km: float,
    attenuation_db_per_km: float,
    qber: float,
    aborted: bool,
    base_secret_bits: int,
    pns_enabled: bool,
    decoy_enabled: bool,
) -> dict:
    """Model Poisson photon-number statistics, PNS splitting risk, and decoy-state defense."""
    p0 = math.exp(-mu)
    p1 = mu * math.exp(-mu)
    p_multi = max(0.0, 1.0 - p0 - p1)

    transmittance = 10.0 ** (-(attenuation_db_per_km * distance_km) / 10.0)
    pns_split_frac = min(1.0, p_multi / max(transmittance, 1e-6)) if pns_enabled else 0.0

    h2 = binary_entropy(min(max(qber, 0.0), 0.5))
    if aborted or base_secret_bits <= 0:
        leaked_bits = 0
        adjusted_bits = 0
    elif not pns_enabled:
        leaked_bits = 0
        adjusted_bits = base_secret_bits
    elif decoy_enabled:
        decoy_overhead_factor = 0.75
        leaked_bits = int(math.ceil(base_secret_bits * pns_split_frac * 0.20))
        adjusted_bits = max(
            0,
            int(math.floor(base_secret_bits * decoy_overhead_factor)) - leaked_bits,
        )
    else:
        leaked_bits = min(
            base_secret_bits,
            int(math.ceil(base_secret_bits * min(1.0, pns_split_frac * (1.0 - h2)))),
        )
        adjusted_bits = max(0, base_secret_bits - leaked_bits)

    single_photon_qber_est = (
        max(0.0, qber - 0.015) if decoy_enabled else min(0.5, qber + 0.02 * pns_split_frac)
    )

    return {
        "p0_pct": p0 * 100.0,
        "p1_pct": p1 * 100.0,
        "p_multi_pct": p_multi * 100.0,
        "transmittance_pct": transmittance * 100.0,
        "pns_split_frac_pct": pns_split_frac * 100.0,
        "leaked_bits": leaked_bits,
        "adjusted_bits": adjusted_bits,
        "single_photon_qber_pct": single_photon_qber_est * 100.0,
    }


def compute_pns_decoy_mu_sweep(
    mu_values: list,
    distance_km: float,
    attenuation_db_per_km: float,
    qber: float,
    ec_efficiency: float = 1.15,
) -> tuple:
    """Compare secret key fraction per pulse vs mean photon number mu with/without decoys."""
    no_decoy_skr = []
    with_decoy_skr = []
    transmittance = 10.0 ** (-(attenuation_db_per_km * distance_km) / 10.0)
    h2 = binary_entropy(min(max(qber, 0.0), 0.5))
    base_factor = max(0.0, 1.0 - (1.0 + ec_efficiency) * h2)

    for m in mu_values:
        p1 = m * math.exp(-m)
        p_multi = max(0.0, 1.0 - math.exp(-m) - p1)
        split_frac = min(1.0, p_multi / max(transmittance, 1e-6))

        vulnerable_factor = max(0.0, base_factor * (1.0 - split_frac))
        no_decoy_skr.append(round(0.5 * transmittance * p1 * vulnerable_factor, 6))

        decoy_factor = max(0.0, base_factor * 0.80)
        with_decoy_skr.append(round(0.5 * transmittance * p1 * decoy_factor, 6))

    return no_decoy_skr, with_decoy_skr


def run_e91_trial(
    n_pairs: int,
    distance_km: float,
    p_error: float,
    attenuation: float,
    eve_enabled: bool,
    eavesdrop_prob: float,
    qber_threshold: float,
    seed_value: int = 0,
) -> dict:
    """Simulate entanglement-based E91 QKD using |Phi+> pairs and CHSH S witness."""
    rng = random.Random(seed_value if seed_value != 0 else None)
    survival_prob = 10.0 ** (-(attenuation * distance_km) / 10.0)

    alice_angles = [rng.choice([0.0, math.pi / 4.0, math.pi / 2.0]) for _ in range(n_pairs)]
    bob_angles = [rng.choice([math.pi / 8.0, math.pi / 4.0, 3.0 * math.pi / 8.0]) for _ in range(n_pairs)]

    survived_pairs = 0
    sifted_alice = []
    sifted_bob = []
    chsh_terms = []

    for a_ang, b_ang in zip(alice_angles, bob_angles):
        if rng.random() > survival_prob:
            continue
        survived_pairs += 1

        shared_bit = rng.randint(0, 1)
        a_bit = shared_bit
        b_bit = shared_bit

        if rng.random() < (p_error * 0.5):
            a_bit ^= 1
        if rng.random() < (p_error * 0.5):
            b_bit ^= 1

        if eve_enabled and eavesdrop_prob > 0 and rng.random() < eavesdrop_prob:
            _ = rng.randint(0, 1)
            if rng.random() < 0.25:
                a_bit ^= 1
            if rng.random() < 0.25:
                b_bit ^= 1

        if abs(a_ang - math.pi / 4.0) < 1e-6 and abs(b_ang - math.pi / 4.0) < 1e-6:
            sifted_alice.append(a_bit)
            sifted_bob.append(b_bit)
        else:
            sa = 1.0 if a_bit == 0 else -1.0
            sb = 1.0 if b_bit == 0 else -1.0
            chsh_terms.append(sa * sb)

    sifted_len = len(sifted_alice)
    mismatches = sum(1 for a, b in zip(sifted_alice, sifted_bob) if a != b)
    e91_qber = (mismatches / sifted_len) if sifted_len > 0 else 0.0

    mean_corr = (sum(chsh_terms) / len(chsh_terms)) if chsh_terms else 1.0
    noise_factor = max(0.0, 1.0 - 2.0 * e91_qber)
    chsh_s = round(2.0 * math.sqrt(2.0) * abs(mean_corr) * noise_factor, 3)

    aborted = (e91_qber >= qber_threshold) or (chsh_s < 2.0 and len(chsh_terms) >= 5)
    h2 = binary_entropy(min(max(e91_qber, 0.0), 0.5))
    est_secret_bits = (
        0
        if aborted or sifted_len == 0
        else max(0, int(math.floor(sifted_len * max(0.0, 1.0 - 2.15 * h2))))
    )

    return {
        "survived_pairs": survived_pairs,
        "sifted_length": sifted_len,
        "mismatches": mismatches,
        "qber": e91_qber,
        "chsh_s": chsh_s,
        "aborted": aborted,
        "est_secret_bits": est_secret_bits,
    }


def compute_skr_curve(
    distances: list,
    attenuation_db_per_km: float,
    p_error: float,
    eve_enabled: bool,
    eavesdrop_prob: float,
    qber_threshold: float,
    ec_efficiency: float = 1.15,
) -> tuple:
    """Compute asymptotic secret key fraction per pulse across distances (km)."""
    effective_eve_qber = 0.25 * eavesdrop_prob if eve_enabled else 0.0
    qber_est = min(0.5, max(0.0, p_error * 0.5 + effective_eve_qber))
    h2 = binary_entropy(qber_est)
    secret_fraction = max(0.0, 1.0 - (1.0 + ec_efficiency) * h2)

    skr_values = []
    for d in distances:
        survival_prob = 10.0 ** (-(attenuation_db_per_km * d) / 10.0)
        if qber_est >= qber_threshold or qber_est >= 0.11:
            skr_values.append(0.0)
        else:
            skr = 0.5 * survival_prob * secret_fraction
            skr_values.append(round(skr, 6))

    return skr_values, qber_est


def build_security_audit_report(
    operator_name: str,
    n_bits: int,
    distance_km: float,
    attenuation: float,
    p_error_pct: float,
    qber_threshold_pct: float,
    seed_input: int,
    survived_count: int,
    survival_pct: float,
    report: dict,
    post_proc: dict,
    mean_photon_mu: float,
    pns_enabled: bool,
    decoy_enabled: bool,
    pns_decoy: dict,
    final_key: list,
    e91_compare_enabled: bool,
    e91_result: dict,
) -> tuple:
    """Build Markdown and JSON representations of the current QKD session audit."""
    timestamp_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    aborted = bool(report["eavesdropping_suspected"])
    status_label = "ABORTED (SECURITY ALERT)" if aborted else "ESTABLISHED (WITHIN THRESHOLD)"
    final_key_str = "".join(map(str, final_key)) if final_key else ""

    payload = {
        "generated_utc": timestamp_utc,
        "operator": operator_name or "Operator",
        "session_status": status_label,
        "seed": int(seed_input),
        "channel_parameters": {
            "transmitted_qubits": int(n_bits),
            "fiber_distance_km": float(distance_km),
            "attenuation_db_per_km": float(attenuation),
            "depolarizing_error_pct": float(p_error_pct),
            "abort_qber_threshold_pct": float(qber_threshold_pct),
            "mean_photon_mu": float(mean_photon_mu),
        },
        "bb84_results": {
            "survived_qubits": int(survived_count),
            "survival_pct": round(float(survival_pct), 2),
            "sifted_bits": int(report["sifted_length"]),
            "mismatches": int(report["mismatches"]),
            "qber_pct": round(float(report["qber"]) * 100.0, 2),
            "eavesdropping_suspected": aborted,
            "final_secret_bits": int(len(final_key)),
            "final_key_preview": final_key_str[:64],
        },
        "post_processing": {
            "qber_sample_bits": int(post_proc["sample_bits"]),
            "raw_key_bits": int(post_proc["raw_key_len"]),
            "block_size": int(post_proc["block_size"]),
            "ec_leaked_bits": int(post_proc["ec_leaked_bits"]),
            "ec_fixed_errors": int(post_proc["ec_fixed_errors"]),
            "reconciled_match_rate_pct": round(float(post_proc["reconciled_match_rate"]), 2),
            "pa_compressed_bits": int(post_proc["pa_compressed_bits"]),
        },
        "pns_and_decoy": {
            "pns_enabled": bool(pns_enabled),
            "decoy_enabled": bool(decoy_enabled),
            "multi_photon_share_pct": round(float(pns_decoy["p_multi_pct"]), 2),
            "pns_split_frac_pct": round(float(pns_decoy["pns_split_frac_pct"]), 2),
            "pns_compromised_bits": int(pns_decoy["leaked_bits"]),
            "pns_adjusted_bits": int(pns_decoy["adjusted_bits"]),
        },
        "e91_comparison": (
            {
                "chsh_s": float(e91_result["chsh_s"]),
                "qber_pct": round(float(e91_result["qber"]) * 100.0, 2),
                "sifted_bits": int(e91_result["sifted_length"]),
                "est_secret_bits": int(e91_result["est_secret_bits"]),
                "aborted": bool(e91_result["aborted"]),
            }
            if e91_compare_enabled
            else None
        ),
    }

    lines = [
        "# QKD Session Security Audit Report",
        "",
        f"- **Generated:** {timestamp_utc}",
        f"- **Operator:** {operator_name or 'Operator'}",
        f"- **Session Status:** {status_label}",
        f"- **Random Seed:** {int(seed_input)}",
        "",
        "## 1. Channel & Source Configuration",
        f"- Transmitted Qubits / Pairs (N): {n_bits}",
        f"- Fiber Distance: {distance_km:.1f} km @ {attenuation:.2f} dB/km",
        f"- Depolarizing Error Rate: {p_error_pct:.1f}%",
        f"- Abort QBER Threshold: {qber_threshold_pct:.1f}%",
        f"- Mean Photon Number (μ): {mean_photon_mu:.2f}",
        "",
        "## 2. BB84 Exchange & Key Metrics",
        f"- Survived Fiber: {survived_count}/{n_bits} ({survival_pct:.1f}%)",
        f"- Sifted Key Bits: {report['sifted_length']}",
        f"- Bit Mismatches: {report['mismatches']}",
        f"- Measured QBER: {report['qber'] * 100.0:.2f}%",
        f"- Eve Suspected: {'Yes' if aborted else 'No'}",
        f"- Final Secret Key Length: {len(final_key)} bits",
        f"- Final Secret Key: {final_key_str if final_key_str else '[NONE]'}",
        "",
        "## 3. Error Correction, Privacy Amplification & PNS/Decoy",
        f"- QBER Sample Bits: {post_proc['sample_bits']} (Raw Key Bits: {post_proc['raw_key_len']})",
        f"- Block Parity + Binary Search: block size {post_proc['block_size']}, {post_proc['ec_leaked_bits']} parity bits leaked, {post_proc['ec_fixed_errors']} errors fixed ({post_proc['reconciled_match_rate']:.1f}% post-EC match)",
        f"- Toeplitz Privacy Amplification: {post_proc['pa_compressed_bits']} bits compressed",
        f"- PNS Attack / Decoy Protection: PNS={'Enabled' if pns_enabled else 'Disabled'}, Decoy={'Enabled' if decoy_enabled else 'Disabled'}, Multi-Photon (n≥2)={pns_decoy['p_multi_pct']:.1f}%, PNS Compromised={pns_decoy['leaked_bits']} bits",
    ]

    if e91_compare_enabled:
        lines.extend([
            "",
            "## 4. E91 Entanglement Comparison",
            f"- CHSH Parameter (|S|): {e91_result['chsh_s']:.3f}",
            f"- E91 QBER: {e91_result['qber'] * 100.0:.2f}%",
            f"- E91 Sifted / Est. Secret Bits: {e91_result['sifted_length']} / {e91_result['est_secret_bits']}",
            f"- E91 Status: {'Aborted' if e91_result['aborted'] else 'Established'}",
        ])

    return "\n".join(lines), json.dumps(payload, indent=2)


def render_plotly_clean(fig: go.Figure) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        st.plotly_chart(fig, use_container_width=True)


def text_to_bits(text: str) -> list:
    bits = []
    for byte in text.encode("utf-8"):
        for shift in range(7, -1, -1):
            bits.append((byte >> shift) & 1)
    return bits


def bits_to_text(bits: list) -> str:
    usable_len = (len(bits) // 8) * 8
    byte_values = bytearray()
    for i in range(0, usable_len, 8):
        val = 0
        for b in bits[i : i + 8]:
            val = (val << 1) | int(b)
        byte_values.append(val)
    return byte_values.decode("utf-8", errors="replace")


def xor_encrypt_decrypt(text: str, key_bits: list) -> tuple:
    plain_bits = text_to_bits(text)
    if not plain_bits or not key_bits:
        return [], "", ""
    key_stream = [key_bits[i % len(key_bits)] for i in range(len(plain_bits))]
    cipher_bits = [p ^ k for p, k in zip(plain_bits, key_stream)]
    recovered_bits = [c ^ k for c, k in zip(cipher_bits, key_stream)]

    cipher_bit_str = "".join(map(str, cipher_bits))
    cipher_hex = (
        f"{int(cipher_bit_str, 2):0{(len(cipher_bit_str) + 3) // 4}x}"
        if cipher_bit_str
        else ""
    )
    recovered_text = bits_to_text(recovered_bits)
    return cipher_bits, cipher_hex, recovered_text


def get_bloch_vector(bit: int, basis: str) -> tuple:
    """Return (x, y, z) Bloch sphere coordinates for a BB84 prepared qubit."""
    if basis == "Z":
        return (0.0, 0.0, 1.0) if bit == 0 else (0.0, 0.0, -1.0)
    return (1.0, 0.0, 0.0) if bit == 0 else (-1.0, 0.0, 0.0)


def build_bloch_figure(bit: int, basis: str) -> go.Figure:
    """Create a 3D Bloch sphere Plotly figure for a single BB84 state."""
    bx, by, bz = get_bloch_vector(bit, basis)

    theta = [i * 2 * math.pi / 60 for i in range(61)]
    cos_t = [math.cos(t) for t in theta]
    sin_t = [math.sin(t) for t in theta]
    zeros = [0.0] * 61

    fig = go.Figure()
    fig.add_trace(
        go.Scatter3d(
            x=cos_t,
            y=sin_t,
            z=zeros,
            mode="lines",
            line=dict(color="gray", width=2),
            name="XY Plane",
            showlegend=False,
        )
    )
    fig.add_trace(
        go.Scatter3d(
            x=cos_t,
            y=zeros,
            z=sin_t,
            mode="lines",
            line=dict(color="gray", width=2),
            name="XZ Plane",
            showlegend=False,
        )
    )
    fig.add_trace(
        go.Scatter3d(
            x=zeros,
            y=cos_t,
            z=sin_t,
            mode="lines",
            line=dict(color="gray", width=2),
            name="YZ Plane",
            showlegend=False,
        )
    )

    fig.add_trace(
        go.Scatter3d(
            x=[0.0, bx],
            y=[0.0, by],
            z=[0.0, bz],
            mode="lines+markers",
            line=dict(color="#ef4444", width=6),
            marker=dict(size=[3, 7], color="#ef4444"),
            name=f"State ({bit}, {basis})",
        )
    )

    fig.add_trace(
        go.Scatter3d(
            x=[0.0, 0.0, 1.15, -1.15],
            y=[0.0, 0.0, 0.0, 0.0],
            z=[1.15, -1.15, 0.0, 0.0],
            mode="text",
            text=["|0⟩ (+Z)", "|1⟩ (-Z)", "|+⟩ (+X)", "|−⟩ (-X)"],
            showlegend=False,
        )
    )

    fig.update_layout(
        title=f"Bloch Sphere — Bit {bit}, Basis {basis}",
        scene=dict(
            xaxis=dict(range=[-1.2, 1.2], title="X"),
            yaxis=dict(range=[-1.2, 1.2], title="Y"),
            zaxis=dict(range=[-1.2, 1.2], title="Z"),
            aspectmode="cube",
        ),
        height=340,
        margin=dict(l=0, r=0, t=35, b=0),
    )
    return fig


@st.cache_resource(show_spinner=False)
def get_prepared_circuit(bit: int, basis: str):
    """Cache reusable single-qubit BB84 preparation circuits for fast inspection."""
    return encode_message([int(bit)], [str(basis)])[0]


def format_circuit_diagram(bit: int, basis: str, bob_basis: str) -> tuple:
    """Build clean text diagrams for Alice preparation and Bob measurement circuits."""
    alice_qc = get_prepared_circuit(bit, basis)
    bob_qc = alice_qc.copy()
    if bob_basis == "X":
        bob_qc.h(0)
    bob_qc.measure_all()
    alice_text = str(alice_qc.draw(output="text")).rstrip()
    bob_text = str(bob_qc.draw(output="text")).rstrip()
    return alice_text, bob_text


def run_single_trial(
    n_bits: int,
    distance_km: float,
    p_error: float,
    attenuation: float,
    eve_enabled: bool,
    eavesdrop_prob: float,
    qber_threshold: float,
) -> dict:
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

    return {
        "alice_bits": alice_bits,
        "alice_bases": alice_bases,
        "transmission_status": transmission_status,
        "eve_bases": eve_bases,
        "eve_bits": eve_bits,
        "bob_bases": bob_bases,
        "bob_results": bob_results,
        "matched_indices": matched_indices,
        "report": report,
    }


@st.cache_data(show_spinner=False)
def run_single_trial_cached(
    n_bits: int,
    distance_km: float,
    p_error: float,
    attenuation: float,
    eve_enabled: bool,
    eavesdrop_prob: float,
    qber_threshold: float,
    seed_input: int,
    sim_nonce: int,
) -> dict:
    """Cache trial execution across UI re-renders while respecting seed and re-run clicks."""
    rng = random.Random(seed_input if seed_input != 0 else (sim_nonce + 101))
    prev_state = random.getstate()
    random.seed(rng.randint(1, 10**9))
    try:
        return run_single_trial(
            n_bits=n_bits,
            distance_km=distance_km,
            p_error=p_error,
            attenuation=attenuation,
            eve_enabled=eve_enabled,
            eavesdrop_prob=eavesdrop_prob,
            qber_threshold=qber_threshold,
        )
    finally:
        random.setstate(prev_state)


@st.cache_data(show_spinner=False)
def compute_eve_qber_sweep(
    n_bits: int,
    distance_km: float,
    p_error: float,
    attenuation: float,
    qber_threshold: float,
    trials_per_point: int,
    base_seed: int,
) -> tuple:
    rng = random.Random(base_seed if base_seed != 0 else 42)
    probs_pct = list(range(0, 105, 10))
    avg_qber_pct = []
    abort_rate_pct = []

    for prob_pct in probs_pct:
        p_eve = prob_pct / 100.0
        qber_samples = []
        aborts = 0

        for _ in range(trials_per_point):
            trial_seed = rng.randint(1, 10**9)
            prev_state = random.getstate()
            random.seed(trial_seed)
            try:
                trial_out = run_single_trial(
                    n_bits=n_bits,
                    distance_km=distance_km,
                    p_error=p_error,
                    attenuation=attenuation,
                    eve_enabled=p_eve > 0,
                    eavesdrop_prob=p_eve,
                    qber_threshold=qber_threshold,
                )
            finally:
                random.setstate(prev_state)

            rep = trial_out["report"]
            if rep["sifted_length"] > 0:
                qber_samples.append(rep["qber"] * 100.0)
            if rep["eavesdropping_suspected"]:
                aborts += 1

        mean_qber = (sum(qber_samples) / len(qber_samples)) if qber_samples else 0.0
        avg_qber_pct.append(round(mean_qber, 2))
        abort_rate_pct.append(round((aborts / trials_per_point) * 100.0, 1))

    return probs_pct, avg_qber_pct, abort_rate_pct


default_bits = int(sim_defaults.get("n_bits", 50))
default_distance = float(sim_defaults.get("distance_km", 15.0))
default_noise_pct = float(round(float(sim_defaults.get("p_error", 0.05)) * 100, 1))
default_attenuation = float(sim_defaults.get("attenuation_db_per_km", 0.2))

state_defaults = {
    "n_bits": default_bits,
    "distance_km": default_distance,
    "p_error_pct": default_noise_pct,
    "attenuation": default_attenuation,
    "eve_enabled": False,
    "eavesdrop_prob_pct": 0,
    "qber_threshold_pct": 15.0,
    "mean_photon_mu": 0.50,
    "pns_enabled": False,
    "decoy_enabled": True,
    "e91_compare_enabled": True,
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
        st.session_state.pns_enabled = False
    elif preset_name == "long_haul":
        st.session_state.n_bits = 200
        st.session_state.distance_km = 80.0
        st.session_state.p_error_pct = 2.0
        st.session_state.attenuation = 0.25
        st.session_state.eve_enabled = False
        st.session_state.eavesdrop_prob_pct = 0
        st.session_state.pns_enabled = True
        st.session_state.decoy_enabled = True
    elif preset_name == "noisy":
        st.session_state.n_bits = 150
        st.session_state.distance_km = 25.0
        st.session_state.p_error_pct = 12.0
        st.session_state.attenuation = 0.20
        st.session_state.eve_enabled = False
        st.session_state.eavesdrop_prob_pct = 0
        st.session_state.pns_enabled = False
    elif preset_name == "eve_attack":
        st.session_state.n_bits = 120
        st.session_state.distance_km = 15.0
        st.session_state.p_error_pct = 2.0
        st.session_state.attenuation = 0.20
        st.session_state.eve_enabled = True
        st.session_state.eavesdrop_prob_pct = 100
        st.session_state.pns_enabled = True
        st.session_state.decoy_enabled = False


def bump_sim_nonce() -> None:
    st.session_state.sim_nonce = int(st.session_state.sim_nonce) + 1


# Sidebar controls
st.sidebar.caption(f"Signed in as: **{st.session_state.operator_name}**")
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
st.sidebar.subheader("Eavesdropper, PNS & Decoy States")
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

mean_photon_mu = st.sidebar.slider(
    "Mean Photon Number (μ)",
    min_value=0.10,
    max_value=0.80,
    step=0.05,
    key="mean_photon_mu",
)
pns_enabled = st.sidebar.toggle("Enable PNS Attack (Multi-Photon)", key="pns_enabled")
decoy_enabled = st.sidebar.toggle(
    "Enable Decoy-State Protection",
    disabled=not pns_enabled,
    key="decoy_enabled",
)

st.sidebar.divider()
st.sidebar.subheader("Protocol Comparison")
e91_compare_enabled = st.sidebar.toggle(
    "Enable E91 Comparison Mode",
    key="e91_compare_enabled",
)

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
st.sidebar.button(
    "Re-run Simulation",
    type="primary",
    width="stretch",
    on_click=bump_sim_nonce,
)

st.sidebar.divider()
if st.sidebar.button("Logout", width="stretch"):
    st.session_state.authenticated = False
    st.session_state.operator_name = ""
    st.rerun()

# Run cached BB84 pipeline for active view
sim_result = run_single_trial_cached(
    n_bits=n_bits,
    distance_km=distance_km,
    p_error=p_error,
    attenuation=attenuation,
    eve_enabled=eve_enabled,
    eavesdrop_prob=eavesdrop_prob,
    qber_threshold=qber_threshold,
    seed_input=int(seed_input),
    sim_nonce=int(st.session_state.sim_nonce),
)

alice_bits = sim_result["alice_bits"]
alice_bases = sim_result["alice_bases"]
transmission_status = sim_result["transmission_status"]
eve_bases = sim_result["eve_bases"]
eve_bits = sim_result["eve_bits"]
bob_bases = sim_result["bob_bases"]
bob_results = sim_result["bob_results"]
matched_indices = sim_result["matched_indices"]
report = sim_result["report"]

survived_count = sum(transmission_status)
survival_pct = (survived_count / n_bits) * 100 if n_bits else 0.0

post_proc = run_error_correction_and_privacy_amplification(
    matched_indices=matched_indices,
    alice_bits=alice_bits,
    bob_results=bob_results,
    qber=report["qber"],
    aborted=report["eavesdropping_suspected"],
    seed_value=int(seed_input),
)

pns_decoy = simulate_pns_and_decoy(
    mu=mean_photon_mu,
    distance_km=distance_km,
    attenuation_db_per_km=attenuation,
    qber=report["qber"],
    aborted=report["eavesdropping_suspected"],
    base_secret_bits=post_proc["final_secret_bits"],
    pns_enabled=pns_enabled,
    decoy_enabled=decoy_enabled,
)

active_secret_bits = (
    pns_decoy["adjusted_bits"] if pns_enabled else post_proc["final_secret_bits"]
)
final_key = (
    post_proc["final_secret_key"][:active_secret_bits]
    if (not report["eavesdropping_suspected"] and active_secret_bits > 0)
    else []
)
key_display = (
    "".join(map(str, final_key))
    if final_key
    else ("[ABORTED]" if report["eavesdropping_suspected"] else "[INSUFFICIENT BITS AFTER PA/PNS]")
)

e91_result = run_e91_trial(
    n_pairs=n_bits,
    distance_km=distance_km,
    p_error=p_error,
    attenuation=attenuation,
    eve_enabled=eve_enabled,
    eavesdrop_prob=eavesdrop_prob,
    qber_threshold=qber_threshold,
    seed_value=(int(seed_input) + 7919) if int(seed_input) != 0 else 0,
)

audit_md, audit_json = build_security_audit_report(
    operator_name=st.session_state.operator_name,
    n_bits=n_bits,
    distance_km=distance_km,
    attenuation=attenuation,
    p_error_pct=p_error_pct,
    qber_threshold_pct=qber_threshold_pct,
    seed_input=int(seed_input),
    survived_count=survived_count,
    survival_pct=survival_pct,
    report=report,
    post_proc=post_proc,
    mean_photon_mu=mean_photon_mu,
    pns_enabled=pns_enabled,
    decoy_enabled=decoy_enabled,
    pns_decoy=pns_decoy,
    final_key=final_key,
    e91_compare_enabled=e91_compare_enabled,
    e91_result=e91_result,
)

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

# Organize views into clean tabs
tab_sim, tab_sweep, tab_walkthrough = st.tabs(
    ["Simulation", "QBER Sweep", "Protocol Walkthrough"]
)

with tab_sim:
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

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Survived Fiber", f"{survived_count}/{n_bits}", f"{survival_pct:.1f}%")
    col2.metric("Sifted Key Bits", f"{report['sifted_length']}")
    col3.metric("Bit Mismatches", f"{report['mismatches']}")
    col4.metric("Measured QBER", f"{report['qber'] * 100:.2f}%")
    col5.metric("Eve Suspected", "Yes" if report["eavesdropping_suspected"] else "No")

    st.code(f"Amplified Shared Key: {key_display}", language="text")

    rep_col1, rep_col2, rep_col3, _ = st.columns([1.2, 1.2, 1.1, 1.5])
    rep_col1.download_button(
        label="Download Audit (Markdown)",
        data=audit_md,
        file_name=f"qkd_audit_{int(distance_km)}km_seed_{int(seed_input)}.md",
        mime="text/markdown",
    )
    rep_col2.download_button(
        label="Download Audit (JSON)",
        data=audit_json,
        file_name=f"qkd_audit_{int(distance_km)}km_seed_{int(seed_input)}.json",
        mime="application/json",
    )
    if rep_col3.button("Save Run to History", width="stretch"):
        db.save_audit_run(
            operator_name=st.session_state.operator_name,
            created_utc=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            distance_km=distance_km,
            qber_pct=report["qber"] * 100.0,
            secret_bits=len(final_key),
            status="ABORTED" if report["eavesdropping_suspected"] else "ESTABLISHED",
            audit_md=audit_md,
        )
        st.toast("Saved simulation run to database.")

    with st.expander("Saved Audit Run History (SQLite)", expanded=False):
        saved_runs = db.list_recent_runs(st.session_state.operator_name)
        if saved_runs:
            st.dataframe(saved_runs, width="stretch", hide_index=True)
        else:
            st.caption("No saved runs in the database yet for this operator.")

    if e91_compare_enabled:
        st.divider()
        st.subheader("E91 (Entanglement-Based QKD) Comparison Mode")
        e91_c1, e91_c2, e91_c3, e91_c4 = st.columns(4)
        e91_c1.metric(
            "E91 CHSH Parameter (|S|)",
            f"{e91_result['chsh_s']:.3f}",
            "Bell violated (>2.0)" if e91_result["chsh_s"] >= 2.0 else "Classical / disturbed",
        )
        e91_c2.metric("E91 QBER", f"{e91_result['qber'] * 100:.2f}%")
        e91_c3.metric(
            "E91 Sifted Bits",
            f"{e91_result['sifted_length']}",
            f"{e91_result['survived_pairs']}/{n_bits} pairs survived",
        )
        e91_c4.metric(
            "E91 Est. Secret Bits",
            f"{e91_result['est_secret_bits']}",
            "Aborted" if e91_result["aborted"] else "Active",
        )

        comp_table = [
            {
                "Metric": "Sifted Key Bits",
                "BB84 (Prepare & Measure)": str(report["sifted_length"]),
                "E91 (Entangled |Φ+⟩)": str(e91_result["sifted_length"]),
            },
            {
                "Metric": "Measured QBER (%)",
                "BB84 (Prepare & Measure)": f"{report['qber'] * 100.0:.2f}",
                "E91 (Entangled |Φ+⟩)": f"{e91_result['qber'] * 100.0:.2f}",
            },
            {
                "Metric": "Final / Est. Secret Bits",
                "BB84 (Prepare & Measure)": str(len(final_key)),
                "E91 (Entangled |Φ+⟩)": str(e91_result["est_secret_bits"]),
            },
            {
                "Metric": "Eavesdropping / Abort Status",
                "BB84 (Prepare & Measure)": "Aborted" if report["eavesdropping_suspected"] else "Established",
                "E91 (Entangled |Φ+⟩)": "Aborted" if e91_result["aborted"] else "Established",
            },
        ]
        st.dataframe(comp_table, width="stretch", hide_index=True)

        fig_e91 = go.Figure()
        fig_e91.add_trace(
            go.Bar(
                name="BB84",
                x=["Sifted Bits", "Final / Est. Secret Bits"],
                y=[report["sifted_length"], len(final_key)],
            )
        )
        fig_e91.add_trace(
            go.Bar(
                name="E91",
                x=["Sifted Bits", "Final / Est. Secret Bits"],
                y=[e91_result["sifted_length"], e91_result["est_secret_bits"]],
            )
        )
        fig_e91.update_layout(
            barmode="group",
            title="BB84 vs. E91 Bit Yield Comparison",
            yaxis_title="Number of Bits",
            height=300,
        )
        render_plotly_clean(fig_e91)

    st.divider()
    st.subheader("Error Correction & Privacy Amplification")
    pp_col1, pp_col2, pp_col3, pp_col4 = st.columns(4)
    pp_col1.metric(
        "QBER Sample Bits (~20%)",
        f"{post_proc['sample_bits']}",
        f"{post_proc['raw_key_len']} raw key bits",
    )
    pp_col2.metric(
        "EC Parity Leaked",
        f"{post_proc['ec_leaked_bits']} bits",
        f"{post_proc['ec_fixed_errors']} errors fixed",
    )
    pp_col3.metric(
        "PA Compressed",
        f"{post_proc['pa_compressed_bits']} bits",
        "Toeplitz hash",
    )
    pp_col4.metric(
        "Post-PA Secret Bits",
        f"{post_proc['final_secret_bits']}",
        f"{post_proc['yield_pct']:.1f}% of sifted",
    )
    st.caption(
        f"Block parity + binary search reconciliation (block size: {post_proc['block_size']}, "
        f"post-EC match rate: {post_proc['reconciled_match_rate']:.1f}%) followed by binary "
        "Toeplitz matrix privacy amplification."
    )

    st.divider()
    st.subheader("Photon-Number Splitting (PNS) Attack & Decoy-State Analysis")
    pns_col1, pns_col2, pns_col3, pns_col4 = st.columns(4)
    pns_col1.metric(
        "Multi-Photon Pulses (n≥2)",
        f"{pns_decoy['p_multi_pct']:.1f}%",
        f"1-photon: {pns_decoy['p1_pct']:.1f}%",
    )
    pns_col2.metric(
        "PNS Split Fraction",
        f"{pns_decoy['pns_split_frac_pct']:.1f}%",
        "Inactive" if not pns_enabled else ("Decoy guarded" if decoy_enabled else "Unprotected"),
    )
    pns_col3.metric(
        "PNS Compromised Bits",
        f"{pns_decoy['leaked_bits']} bits",
        f"1-ph QBER est: {pns_decoy['single_photon_qber_pct']:.2f}%",
    )
    pns_col4.metric(
        "PNS-Adjusted Secret Bits",
        f"{active_secret_bits} bits",
        "Decoy active" if (pns_enabled and decoy_enabled) else ("PNS off" if not pns_enabled else "No decoy"),
    )
    st.caption(
        f"Poisson source at μ = {mean_photon_mu:.2f} (vacuum: {pns_decoy['p0_pct']:.1f}%, "
        f"channel transmittance: {pns_decoy['transmittance_pct']:.1f}%). Decoy states separate "
        "single-photon contributions from multi-photon pulses vulnerable to PNS splitting."
    )

    mu_grid = [round(0.10 + 0.05 * i, 2) for i in range(15)]
    no_decoy_curve, with_decoy_curve = compute_pns_decoy_mu_sweep(
        mu_values=mu_grid,
        distance_km=distance_km,
        attenuation_db_per_km=attenuation,
        qber=report["qber"],
    )
    fig_pns = go.Figure()
    fig_pns.add_trace(
        go.Scatter(
            x=mu_grid,
            y=no_decoy_curve,
            mode="lines+markers",
            name="PNS Attack (No Decoy States)",
        )
    )
    fig_pns.add_trace(
        go.Scatter(
            x=mu_grid,
            y=with_decoy_curve,
            mode="lines+markers",
            name="Decoy-State Protected",
        )
    )
    fig_pns.add_vline(
        x=mean_photon_mu,
        line_dash="dash",
        annotation_text=f"μ = {mean_photon_mu:.2f}",
    )
    fig_pns.update_layout(
        title="Secret Key Fraction vs. Mean Photon Number (μ) Under PNS Attack",
        xaxis_title="Mean Photon Number (μ)",
        yaxis_title="Secret Key Bits per Pulse",
        height=340,
    )
    render_plotly_clean(fig_pns)

    st.divider()
    st.subheader("Live Message Encryption & Decryption Demo")

    if report["eavesdropping_suspected"] or not final_key:
        st.warning(
            "Encryption is locked because no final key is available (aborted or too few "
            "bits remaining after sifting, EC, privacy amplification, or PNS adjustment). "
            "Try 'Ideal Fiber' or increase Transmitted Qubits (N)."
        )
    else:
        secret_msg = st.text_input(
            "Enter a message to encrypt with the BB84 key",
            value="",
            placeholder="enter a message",
        )
        cipher_bits, cipher_hex, recovered_msg = xor_encrypt_decrypt(secret_msg, final_key)

        enc_col, dec_col = st.columns(2)
        with enc_col:
            st.caption(
                f"Encrypted Output ({len(cipher_bits)} bits, XORed with {len(final_key)}-bit key)"
            )
            st.code(
                f"Hex:  {cipher_hex if cipher_hex else '-'}\nBits: {''.join(map(str, cipher_bits)) if cipher_bits else '-'}",
                language="text",
            )
        with dec_col:
            st.caption("decrypted message")
            st.code(
                recovered_msg if recovered_msg else "decrypted message",
                language="text",
            )

    st.divider()
    left_chart, right_chart = st.columns(2)

    with left_chart:
        distances = [float(d) for d in range(0, 155, 5)]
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
        render_plotly_clean(fig_loss)

    with right_chart:
        stages = ["Sent", "Survived Fiber", "Matching Bases", "Final Key"]
        counts = [
            n_bits,
            survived_count,
            report["sifted_length"],
            len(final_key),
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
        render_plotly_clean(fig_funnel)

    st.divider()
    skr_distances = [float(d) for d in range(0, 155, 5)]
    skr_values, est_qber_for_skr = compute_skr_curve(
        distances=skr_distances,
        attenuation_db_per_km=attenuation,
        p_error=p_error,
        eve_enabled=eve_enabled,
        eavesdrop_prob=eavesdrop_prob,
        qber_threshold=qber_threshold,
    )

    fig_skr = go.Figure()
    fig_skr.add_trace(
        go.Scatter(
            x=skr_distances,
            y=skr_values,
            mode="lines",
            name="Secret Key Rate (bits / pulse)",
        )
    )
    fig_skr.add_vline(
        x=distance_km,
        line_dash="dash",
        annotation_text=f"Current: {distance_km:.0f} km",
    )
    fig_skr.update_layout(
        title=(
            f"Secret Key Rate vs. Fiber Distance "
            f"(Est. QBER: {est_qber_for_skr * 100:.2f}%, {attenuation:.2f} dB/km)"
        ),
        xaxis_title="Fiber Distance (km)",
        yaxis_title="Secret Key Bits per Transmitted Pulse",
        yaxis_range=[0, max(0.05, max(skr_values) * 1.15 if skr_values else 0.05)],
        height=350,
    )
    render_plotly_clean(fig_skr)

    with st.expander("Inspect Bit-by-Bit Transmission Log", expanded=False):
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

with tab_sweep:
    st.subheader("QBER Sweep Across Eve Interception Probability")
    sweep_col1, sweep_col2 = st.columns([1, 3])
    with sweep_col1:
        trials_per_point = st.select_slider(
            "Trials per Interception Step",
            options=[5, 10, 20, 30],
            value=10,
        )
        st.caption(
            "Intercept-resend eavesdropping in BB84 introduces roughly 0.25 × p_eve "
            "additional bit errors on sifted bits (reaching ~25% at 100% interception), "
            "plus baseline channel noise."
        )

    probs_pct, avg_qber_pct, abort_rate_pct = compute_eve_qber_sweep(
        n_bits=n_bits,
        distance_km=distance_km,
        p_error=p_error,
        attenuation=attenuation,
        qber_threshold=qber_threshold,
        trials_per_point=trials_per_point,
        base_seed=int(seed_input),
    )

    with sweep_col2:
        fig_sweep = go.Figure()
        fig_sweep.add_trace(
            go.Scatter(
                x=probs_pct,
                y=avg_qber_pct,
                mode="lines+markers",
                name="Mean Measured QBER (%)",
            )
        )
        fig_sweep.add_trace(
            go.Scatter(
                x=probs_pct,
                y=abort_rate_pct,
                mode="lines+markers",
                line=dict(dash="dot"),
                name="Key Abort Rate (%)",
            )
        )
        fig_sweep.add_hline(
            y=qber_threshold_pct,
            line_dash="dash",
            annotation_text=f"Abort Threshold ({qber_threshold_pct:.1f}%)",
        )
        fig_sweep.update_layout(
            title="QBER & Abort Rate vs. Eve Interception Probability",
            xaxis_title="Eve Interception Probability (%)",
            yaxis_title="Percentage (%)",
            xaxis_range=[0, 102],
            height=380,
        )
        render_plotly_clean(fig_sweep)

with tab_walkthrough:
    st.subheader("BB84 Stage-by-Stage Walkthrough")
    st.caption("Snapshot of the first 12 transmitted qubits from your current simulation run.")

    sample_n = min(12, n_bits)
    preview_rows = rows[:sample_n]

    st.markdown("**1. Alice State Preparation (`alice.py`)**")
    st.write(
        "Alice generates random bits (`0` or `1`) and random bases (`Z` rectilinear or `X` diagonal), "
        "encoding each qubit into its corresponding BB84 quantum state."
    )
    st.code(
        f"Alice Bits  [:{sample_n}]: {' '.join(map(str, alice_bits[:sample_n]))}\n"
        f"Alice Bases [:{sample_n}]: {' '.join(alice_bases[:sample_n])}",
        language="text",
    )

    st.markdown("**2. Quantum Channel & Eve Interception (`channel.py`, `eve.py`)**")
    st.write(
        f"Photons travel over {distance_km:.1f} km of fiber at {attenuation:.2f} dB/km attenuation "
        f"({survived_count}/{n_bits} survived) with {p_error_pct:.1f}% depolarizing error probability. "
        + (
            f"Eve intercepts with probability {eavesdrop_prob_pct}% using random bases and resends states."
            if eve_enabled and eavesdrop_prob > 0
            else "Eve is currently inactive."
        )
    )
    st.code(
        f"Survived    [:{sample_n}]: {' '.join('1' if s else '0' for s in transmission_status[:sample_n])}\n"
        f"Eve Bases   [:{sample_n}]: {' '.join(str(b) if b is not None else '-' for b in eve_bases[:sample_n])}",
        language="text",
    )

    st.markdown("**3. Bob Measurement, Sifting & QBER Check (`bob.py`, `sifting.py`, `analysis.py`)**")
    st.write(
        "Bob measures surviving qubits in randomly chosen `Z` or `X` bases. Over a public classical channel, "
        "Alice and Bob keep only indices where their bases matched (sifting) and compare QBER against "
        f"the {qber_threshold_pct:.1f}% abort threshold."
    )
    st.code(
        f"Bob Bases   [:{sample_n}]: {' '.join(bob_bases[:sample_n])}\n"
        f"Bob Results [:{sample_n}]: {' '.join(str(r) if r is not None else '-' for r in bob_results[:sample_n])}\n"
        f"Sifted Bits / Mismatches / QBER: {report['sifted_length']} / {report['mismatches']} / {report['qber'] * 100:.2f}%",
        language="text",
    )

    st.dataframe(preview_rows, width="stretch", hide_index=True)

    st.divider()
    st.subheader("Interactive Qubit Circuit & Bloch Sphere Inspector")
    insp_idx = st.slider(
        "Select Qubit Index to Inspect",
        min_value=0,
        max_value=max(0, n_bits - 1),
        value=0,
        key="inspect_qubit_idx",
    )

    insp_bit = alice_bits[insp_idx]
    insp_basis = alice_bases[insp_idx]
    insp_bob_basis = bob_bases[insp_idx]
    insp_survived = transmission_status[insp_idx]
    insp_eve_basis = eve_bases[insp_idx]
    insp_eve_bit = eve_bits[insp_idx]
    insp_bob_bit = bob_results[insp_idx]

    alice_diagram, bob_diagram = format_circuit_diagram(insp_bit, insp_basis, insp_bob_basis)

    vis_left, vis_right = st.columns([1.2, 1])
    with vis_left:
        st.markdown("**Alice Preparation Circuit (`alice.py`)**")
        st.code(alice_diagram, language="text")

        st.markdown(f"**Bob Measurement Circuit (Basis `{insp_bob_basis}`)**")
        st.code(bob_diagram, language="text")

        eve_summary = (
            f"{insp_eve_basis} / {insp_eve_bit}"
            if insp_eve_basis is not None and insp_eve_bit is not None
            else "-"
        )
        bob_summary = str(insp_bob_bit) if insp_bob_bit is not None else "-"
        st.text(
            f"Qubit #{insp_idx}: Alice sent bit {insp_bit} in {insp_basis} basis | "
            f"Survived: {'Yes' if insp_survived else 'No'} | "
            f"Eve: {eve_summary} | "
            f"Bob measured {bob_summary} in {insp_bob_basis} basis"
        )

    with vis_right:
        bloch_fig = build_bloch_figure(insp_bit, insp_basis)
        render_plotly_clean(bloch_fig)