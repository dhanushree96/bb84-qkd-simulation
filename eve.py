import random
from qiskit import QuantumCircuit
from qiskit_aer import AerSimulator


def intercept_and_resend(circuits, transmission_status, eavesdrop_prob=1.0):
    """
    Simulates an intercept-resend attack by Eve on surviving qubits.
    Returns modified circuits and Eve's guessed bases/bits.
    """
    simulator = AerSimulator()
    modified_circuits = []
    eve_bases = []
    eve_bits = []

    for qc, survived in zip(circuits, transmission_status):
        if not survived or qc is None:
            modified_circuits.append(None)
            eve_bases.append(None)
            eve_bits.append(None)
            continue

        if random.random() > eavesdrop_prob:
            modified_circuits.append(qc)
            eve_bases.append(None)
            eve_bits.append(None)
            continue

        basis = random.choice(["Z", "X"])
        eve_bases.append(basis)

        # Measure in Eve's chosen basis
        measure_qc = qc.copy()
        if basis == "X":
            measure_qc.h(0)
        measure_qc.measure_all()

        result = simulator.run(measure_qc, shots=1).result()
        counts = result.get_counts()
        measured_bit = int(list(counts.keys())[0].replace(" ", "")[0])
        eve_bits.append(measured_bit)

        # Re-prepare state based on Eve's measurement and basis
        resent_qc = QuantumCircuit(1)
        if measured_bit == 1:
            resent_qc.x(0)
        if basis == "X":
            resent_qc.h(0)

        modified_circuits.append(resent_qc)

    return modified_circuits, eve_bases, eve_bits