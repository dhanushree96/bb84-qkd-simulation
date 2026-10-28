import random
from alice import encode_message
from channel import apply_channel_noise

print("--- Running Local BB84 Alice & Channel Test ---")

# 1. Define number of bits and generate random bits/bases for Alice
n_bits = 10
alice_bits = [random.randint(0, 1) for _ in range(n_bits)]
alice_bases = [random.choice(['Z', 'X']) for _ in range(n_bits)]

# 2. Generate circuits using alice.py
alice_circuits = encode_message(alice_bits, alice_bases)
print(f"Alice Bits:   {alice_bits}")
print(f"Alice Bases:  {alice_bases}")
print(f"Generated {len(alice_circuits)} quantum circuits.")

# 3. Test Channel applying noise using channel.py
noisy_circuits, noise_model = apply_channel_noise(alice_circuits, p_error=0.05)
print("Channel noise successfully applied!")
print("Test completed successfully without errors!")