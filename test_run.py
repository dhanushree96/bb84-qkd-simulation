import random
from alice import encode_message
from channel import apply_channel_noise

print("--- Running Advanced BB84 Alice & Channel Test ---")

# 1. Generate Alice's states
n_bits = 20
alice_bits = [random.randint(0, 1) for _ in range(n_bits)]
alice_bases = [random.choice(['Z', 'X']) for _ in range(n_bits)]
alice_circuits = encode_message(alice_bits, alice_bases)

# 2. Pass through channel with 15 km of fiber distance and 5% noise
surviving_circuits, transmission_status, noise_model = apply_channel_noise(
    alice_circuits, 
    p_error=0.05, 
    distance_km=15.0
)

surviving_count = sum(transmission_status)
print(f"Alice sent {n_bits} photons. {surviving_count} survived the 15km fiber journey.")
print("Advanced channel test completed successfully!")