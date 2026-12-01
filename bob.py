import random
from qiskit_aer import AerSimulator


def measure_message(circuits, transmission_status, noise_model=None):
    """
    Bob randomly selects measurement bases ('Z' or 'X') and measures
    surviving circuits using Qiskit AerSimulator with the channel noise_model.
    """
    simulator = AerSimulator(noise_model=noise_model) if noise_model else AerSimulator()
    bob_bases = []
    bob_results = []

    for qc, survived in zip(circuits, transmission_status):
        basis = random.choice(["Z", "X"])
        bob_bases.append(basis)

        if not survived or qc is None:
            bob_results.append(None)
            continue

        measure_qc = qc.copy()
        if basis == "X":
            measure_qc.h(0)
        measure_qc.measure_all()

        result = simulator.run(measure_qc, shots=1).result()
        counts = result.get_counts()
        measured_bit = int(list(counts.keys())[0].replace(" ", "")[0])
        bob_results.append(measured_bit)

    return bob_bases, bob_results