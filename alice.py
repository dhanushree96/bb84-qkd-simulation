import random
from qiskit import QuantumCircuit

def encode_message(bits, bases):
    message = []
    for bit, basis in zip(bits, bases):
        qc = QuantumCircuit(1, 1)
        if bit == 1:
            qc.x(0)
        if basis == 'X':
            qc.h(0)
        message.append(qc)
    return message

if __name__ == '__main__':
    n_bits = 10
    alice_bits = [random.randint(0, 1) for _ in range(n_bits)]
    alice_bases = [random.choice(['Z', 'X']) for _ in range(n_bits)]
    alice_circuits = encode_message(alice_bits, alice_bases)
    print("--- ALICE'S PREPARATION ---")
    print("Alice's Bits:  ", alice_bits)
    print("Alice's Bases: ", alice_bases)
    print(f"Successfully generated {len(alice_circuits)} quantum states ready for transmission!")
