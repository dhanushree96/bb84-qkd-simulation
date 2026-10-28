import random
from qiskit import QuantumCircuit
from qiskit_aer import AerSimulator

def alice_preparation(n_bits):
    bits = [random.randint(0, 1) for _ in range(n_bits)]
    bases = [random.choice(['Z', 'X']) for _ in range(n_bits)]
    circuits = []
    for bit, basis in zip(bits, bases):
        qc = QuantumCircuit(1, 1)
        if bit == 1:
            qc.x(0)
        if basis == 'X':
            qc.h(0)
        circuits.append(qc)
    return bits, bases, circuits

def bob_measurement(circuits, n_bits):
    simulator = AerSimulator()
    bob_bases = [random.choice(['Z', 'X']) for _ in range(n_bits)]
    bob_results = []
    for i in range(n_bits):
        qc = circuits[i].copy()
        bob_basis = bob_bases[i]
        if bob_basis == 'X':
            qc.h(0)
        qc.measure(0, 0)
        job = simulator.run(qc, shots=1)
        result = job.result().get_counts()
        measured_bit = int(list(result.keys())[0])
        bob_results.append(measured_bit)
    return bob_bases, bob_results

if __name__ == '__main__':
    n_bits = 10
    alice_bits, alice_bases, circuits = alice_preparation(n_bits)
    bob_bases, bob_results = bob_measurement(circuits, n_bits)
    print("--- BB84 TRANSMISSION SIMULATION ---")
    print("Alice Bits:  ", alice_bits)
    print("Alice Bases: ", alice_bases)
    print("-----------------------------------")
    print("Bob Bases:   ", bob_bases)
    print("Bob Results: ", bob_results)
