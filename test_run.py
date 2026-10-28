import random
from alice import encode_message
from channel import apply_channel_noise
from config_loader import load_config

print("--- Running Config-Driven BB84 Test ---")

# 1. Load settings from config.yaml
config = load_config()
sim_config = config["simulation"]

n_bits = sim_config["n_bits"]
p_error = sim_config["p_error"]
distance_km = sim_config["distance_km"]
attenuation = sim_config["attenuation_db_per_km"]

print(f"Loaded Config -> Bits: {n_bits}, Distance: {distance_km}km, Noise: {p_error*100}%")

# 2. Generate Alice's states
alice_bits = [random.randint(0, 1) for _ in range(n_bits)]
alice_bases = [random.choice(['Z', 'X']) for _ in range(n_bits)]
alice_circuits = encode_message(alice_bits, alice_bases)

# 3. Pass through channel using config settings
surviving_circuits, transmission_status, noise_model = apply_channel_noise(
    alice_circuits, 
    p_error=p_error, 
    distance_km=distance_km,
    attenuation_db_per_km=attenuation
)

surviving_count = sum(transmission_status)
print(f"Alice sent {n_bits} photons. {surviving_count} survived the fiber journey.")
print("Config-driven test completed successfully!")