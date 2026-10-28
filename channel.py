import random
from qiskit_aer.noise import NoiseModel, depolarizing_error

def apply_channel_noise(circuits, p_error=0.05, distance_km=10.0, attenuation_db_per_km=0.2):
    """
    Applies realistic quantum channel effects:
    1. Distance-based photon loss (attenuation in optical fiber).
    2. Depolarizing noise for surviving qubits.
    """
    
    # 1. Calculate survival probability using the Beer-Lambert law / dB loss
    # Formula: Power ratio = 10^(-alpha * L / 10)
    survival_probability = 10 ** (- (attenuation_db_per_km * distance_km) / 10.0)
    
    surviving_circuits = []
    transmission_status = [] # Keeps track of whether each photon made it (True/False)
    
    for qc in circuits:
        # Check if photon is lost due to fiber attenuation
        if random.random() < survival_probability:
            surviving_circuits.append(qc)
            transmission_status.append(True)
        else:
            surviving_circuits.append(None) # Photon lost in fiber!
            transmission_status.append(False)

    # 2. Build Qiskit Noise Model for the surviving qubits
    noise_model = NoiseModel()
    if p_error > 0:
        error = depolarizing_error(p_error, 1)
        # Apply depolarizing error to single-qubit gates (like H and X)
        noise_model.add_all_qubit_quantum_error(error, ['h', 'x', 'id'])

    print(f"[Channel] Fiber Distance: {distance_km} km | Survival Rate: {survival_probability*100:.1f}%")
    print(f"[Channel] Depolarizing Noise Error Rate: {p_error * 100}%")
    
    return surviving_circuits, transmission_status, noise_model