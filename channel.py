from qiskit_aer.noise import NoiseModel, depolarizing_error

def apply_channel_noise(circuits, p_error=0.05):
    """
    Applies realistic quantum channel noise (depolarizing noise) 
    to the list of quantum circuits prepared by Alice.
    
    Parameters:
    - circuits (list): List of QuantumCircuit objects from alice.py
    - p_error (float): Probability of depolarization/error in the channel (default: 5%)
    
    Returns:
    - circuits (list): The original circuits (to be executed with the noise model on Bob's side)
    - noise_model (NoiseModel): The Qiskit noise model object simulating channel degradation
    """
    # Initialize an empty Qiskit noise model
    noise_model = NoiseModel()
    
    # Define a single-qubit depolarizing error with probability p_error
    error = depolarizing_error(p_error, 1)
    
    # Register this error onto standard gates used during state preparation
    noise_model.add_all_qubit_quantum_error(error, ['x', 'h'])
    
    print(f"[Channel] Applied depolarizing noise model with error rate: {p_error * 100}%")
    
    # Return both the circuits and the noise model 
    # (Your friend can pass this noise_model directly into her AerSimulator runs)
    return circuits, noise_model