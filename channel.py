# channel.py
# Author: Person A (Alice & Channel Domain)
# Description: Simulates the quantum channel with configurable environmental noise (bit-flips and phase-flips).

import random
from qiskit import QuantumCircuit

def apply_channel_noise(circuits, error_rate=0.0):
    """
    Takes a list of QuantumCircuits from Alice and applies probabilistic 
    quantum noise (bit-flips / phase-flips) to simulate a noisy quantum channel.
    
    Parameters:
        circuits (list): List of QuantumCircuit objects from Alice.
        error_rate (float): Probability of an error occurring per qubit (0.0 to 1.0).
                            e.g., 0.05 means a 5% chance of noise per qubit.
                            
    Returns:
        noisy_circuits (list): The modified QuantumCircuits after passing through the channel.
    """
    noisy_circuits = []
    
    print(f"\n--- QUANTUM CHANNEL SIMULATION ---")
    print(f"Transmission Error Rate: {error_rate * 100}%")
    
    for i, qc in enumerate(circuits):
        # Create a copy of the circuit so we don't mutate Alice's original state destructively
        noisy_qc = qc.copy()
        
        # Simulate environmental noise with probability = error_rate
        if random.random() < error_rate:
            # Randomly choose between a Bit-Flip (X-gate), Phase-Flip (Z-gate), or both (Y-gate)
            error_type = random.choice(['bit', 'phase', 'both'])
            
            if error_type == 'bit':
                noisy_qc.x(0)  # Bit-flip (X error)
            elif error_type == 'phase':
                noisy_qc.z(0)  # Phase-flip (Z error)
            elif error_type == 'both':
                noisy_qc.y(0)  # Bit and Phase flip (Y error)
                
        noisy_circuits.append(noisy_qc)
        
    print(f"Successfully transmitted {len(noisy_circuits)} quantum states through the noisy channel!")
    return noisy_circuits

# Quick local test if run directly
# Quick local test if run directly
# Quick local test if run directly
if __name__ == "__main__":
    import random
    from alice import encode_message
    
    # Test generation and channel transmission with a 10% error rate
    test_bits = [random.randint(0, 1) for _ in range(5)]
    test_bases = [random.choice(['Z', 'X']) for _ in range(5)]
    test_circuits = encode_message(test_bits, test_bases)
    
    transmitted_circuits = apply_channel_noise(test_circuits, error_rate=0.10)
    print("Channel module test completed successfully!")