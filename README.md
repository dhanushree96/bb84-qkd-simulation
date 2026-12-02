# BB84 Quantum Key Distribution (QKD) Simulation Dashboard

An interactive end-to-end simulation of the **BB84 Quantum Key Distribution protocol** built with **Qiskit**, **Python**, and **Streamlit**. The dashboard models quantum state preparation, fiber-optic photon attenuation, depolarizing channel noise, intercept-resend eavesdropping (Eve), key sifting, QBER security thresholding, post-processing yield estimation, secret key rate curves, qubit circuit/Bloch sphere inspection, and live XOR message encryption.

**Live Interactive Demo:** [Launch on Streamlit Community Cloud](https://bb84-qkd-simulation-i4y8ikp3bh7raysq8xylls.streamlit.app)

---

## Key Features

- **Operator Access Portal:** Authenticated sign-in screen (`alice` / `bb84qkd`) with a one-click **Quick Demo Access** button for live presentations.
- **Scenario Presets:** Instant sidebar presets for *Ideal Fiber*, *Long-Haul Loss*, *Noisy Channel*, and *Eve Attack*.
- **Quantum Channel & Noise Modeling:** Simulates exponential photon survival across configurable fiber distances (`km`) and attenuation (`dB/km`), alongside depolarizing quantum noise.
- **Intercept-Resend Eavesdropping (Eve):** Configurable interception probability demonstrating the ~25% QBER signature caused by basis-mismatch disturbance.
- **Post-Processing & Secret Key Yield:** Estimates sifted key reduction across QBER sampling, error-correction reconciliation, and privacy amplification, paired with a **Secret Key Rate (SKR) vs. Fiber Distance** curve.
- **Live XOR Encryption Demo:** Encrypts and decrypts custom text messages in real time using the established BB84 shared key (automatically locked when QBER exceeds the abort threshold).
- **QBER Sweep, Circuit/Bloch Inspector & Walkthrough:** Interactive Plotly charts for QBER sweeps, a per-qubit circuit and 3D Bloch sphere inspector in the Protocol Walkthrough tab, and a qubit-by-qubit transmission log with CSV export.

---

## Project Architecture

```text
bb84-qkd-simulation/
├── app.py                          # Streamlit dashboard, auth gate, visualizations & XOR demo
├── alice.py                        # Random bit/basis generation & BB84 Qiskit state encoding
├── channel.py                      # Fiber attenuation & depolarizing noise model
├── eve.py                          # Intercept-resend eavesdropping simulation
├── bob.py                          # Random basis selection & quantum measurement
├── sifting.py                      # Classical basis reconciliation & key sifting
├── analysis.py                     # QBER calculation & eavesdropping threshold detection
├── config_loader.py                # YAML configuration loader
├── config.yaml                     # Default simulation and authentication parameters
├── main.py                         # CLI simulation entry point
├── test_run.py                     # Verification test runner
├── requirements.txt                # Python dependencies for local & cloud deployment
└── Launch_BB84_Dashboard.command   # One-click macOS Finder launcher
