import random
from alice import encode_message
from channel import apply_channel_noise
from config_loader import load_config
from eve import intercept_and_resend
from bob import measure_message
from sifting import sift_keys
from analysis import analyze_qber


def run_bb84_simulation(eve_present=False, eavesdrop_prob=1.0):
    config = load_config()
    sim = config.get("simulation", {})

    n_bits = sim.get("n_bits", 50)
    p_error = sim.get("p_error", 0.05)
    distance_km = sim.get("distance_km", 15.0)
    attenuation = sim.get("attenuation_db_per_km", 0.2)

    print("=== STARTING FULL BB84 QKD SIMULATION ===")
    print(
        f"Config -> Bits: {n_bits}, Distance: {distance_km} km, "
        f"Noise: {p_error * 100:.1f}%, Eve: {eve_present}"
    )

    # 1. Alice prepares states
    alice_bits = [random.randint(0, 1) for _ in range(n_bits)]
    alice_bases = [random.choice(["Z", "X"]) for _ in range(n_bits)]
    alice_circuits = encode_message(alice_bits, alice_bases)

    # 2. Quantum channel (photon attenuation + depolarizing noise)
    surviving_circuits, transmission_status, noise_model = apply_channel_noise(
        alice_circuits,
        p_error=p_error,
        distance_km=distance_km,
        attenuation_db_per_km=attenuation,
    )

    # 3. Optional Eve interception
    channel_circuits = surviving_circuits
    if eve_present:
        channel_circuits, _, _ = intercept_and_resend(
            surviving_circuits,
            transmission_status,
            eavesdrop_prob=eavesdrop_prob,
        )

    # 4. Bob measures incoming states
    bob_bases, bob_results = measure_message(
        channel_circuits,
        transmission_status,
        noise_model=noise_model,
    )

    # 5. Sifting
    sifted_alice, sifted_bob, _ = sift_keys(
        alice_bits, alice_bases, bob_bases, bob_results
    )

    # 6. Analysis & QBER
    report = analyze_qber(sifted_alice, sifted_bob)

    print(f"Survived Channel : {sum(transmission_status)} / {n_bits}")
    print(f"Sifted Key Length: {report['sifted_length']}")
    print(f"Bit Mismatches   : {report['mismatches']}")
    print(f"QBER             : {report['qber'] * 100:.2f}%")
    print(f"Eve Suspected?   : {report['eavesdropping_suspected']}")
    print(f"Final Key Bits   : {''.join(map(str, report['final_key'])) or '[ABORTED]'}")
    print("=== SIMULATION COMPLETE ===\n")


if __name__ == "__main__":
    run_bb84_simulation(eve_present=False)
    run_bb84_simulation(eve_present=True, eavesdrop_prob=1.0)