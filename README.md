# BB84 Quantum Key Distribution (QKD) Simulation Dashboard

An interactive Streamlit and Qiskit dashboard simulating quantum key distribution over optical fiber channels, complete with eavesdropping detection, bit-level post-processing, photon-number splitting (PNS) and decoy-state modeling, entanglement-based E91 comparison, circuit inspection, and downloadable session audit reports.

**Live Interactive Demo:** [Launch on Streamlit Community Cloud](https://bb84-qkd-simulation-i4y8ikp3bh7raysq8xylls.streamlit.app)


## Key Features

### 1. Operator Access & Channel Controls
* **Operator Portal:** Sign-in flow with configurable credentials (`config_loader.py` / `st.secrets`) and quick demo access.
* **Scenario Presets:** One-click presets for **Ideal Fiber**, **Long-Haul Loss**, **Noisy Channel**, and **Eve Attack**.
* **Fiber & Noise Parameters:** Adjust transmitted qubits/pairs ($N$), fiber distance ($\text{km}$), fiber attenuation ($\text{dB/km}$), depolarizing error rate (%), abort QBER threshold (%), and random seed (or trigger fresh runs via **Re-run Simulation**).

### 2. BB84 Pipeline & Post-Processing
* **Quantum Transmission & Sifting:** Encodes Alice's bits in `Z` and `X` bases (`alice.py`), applies fiber attenuation and depolarizing noise (`channel.py`), models optional Eve intercept-resend attacks (`eve.py`), measures on Bob's side (`bob.py`), and sifts matching bases (`sifting.py` and `analysis.py`).
* **Error Correction & Privacy Amplification:**
  * Reserves ~20% of sifted bits for QBER sampling.
  * Runs block-by-block parity checks with binary search reconciliation on Bob's key bits (`reconcile_blocks_binary_search`), tracking leaked parity bits and corrected errors.
  * Compresses reconciled key material via binary Toeplitz matrix hashing (`toeplitz_privacy_amplification`) to produce the final secret key.
* **Live XOR Encryption & Decryption Demo:** Encrypts and decrypts user-entered text in hex and bit form using the established secret key.

### 3. PNS Attack & Decoy-State BB84 Analysis
* Models Poisson photon-number statistics ($P(0)$, $P(1)$, $P(n \ge 2)$) for a configurable mean photon number $\mu$.
* Evaluates multi-photon splitting risk under fiber transmittance and compares secret key fraction vs. $\mu$ **with** vs. **without** decoy-state protection.

### 4. E91 (Entanglement-Based QKD) Comparison Mode
* Simulates shared $\vert{}\Phi^+\rangle$ Bell pairs across fiber loss, depolarizing noise, and eavesdropping.
* Tracks the CHSH witness parameter ($\vert{}S\vert{}$), E91 QBER, sifted/secret bit counts, and side-by-side yield comparisons against BB84.

### 5. Analytics, Qubit Inspector & Exports
* **Visualizations:** Fiber survival curve, key-bit reduction funnel, asymptotic Secret Key Rate (SKR) vs. fiber distance curve, PNS vs. $\mu$ curve, and multi-trial QBER/abort sweep across Eve interception probabilities.
* **Interactive Qubit Circuit & Bloch Sphere Inspector:** Inspect individual qubits with cached single-qubit circuit templates (`get_prepared_circuit`), Alice/Bob circuit diagrams, and a 3D Plotly Bloch sphere.
* **Downloadable Reports & Logs:** Export the current session's security audit as **Markdown (`.md`)** or **JSON (`.json`)**, plus a bit-by-bit transmission log as **CSV (`.csv`)**.

## Project Structure

```text
.
├── app.py              # Main Streamlit dashboard, post-processing, PNS/decoy, E91 & audit export
├── alice.py            # BB84 state preparation circuits
├── bob.py              # Bob basis selection and qubit measurement
├── channel.py          # Fiber attenuation and depolarizing noise model
├── eve.py              # Intercept-resend eavesdropper simulation
├── sifting.py          # Basis reconciliation / key sifting
├── analysis.py         # QBER calculation and threshold abort check
└── config_loader.py    # Simulation and auth configuration loader

