def analyze_qber(sifted_alice, sifted_bob, qber_threshold=0.15):
    """
    Calculates QBER between Alice's and Bob's sifted keys and checks
    whether eavesdropping/excessive noise is likely.
    """
    if not sifted_alice or not sifted_bob:
        return {
            "sifted_length": 0,
            "mismatches": 0,
            "qber": 0.0,
            "eavesdropping_suspected": False,
            "final_key": [],
        }

    mismatches = sum(1 for a, b in zip(sifted_alice, sifted_bob) if a != b)
    qber = mismatches / len(sifted_alice)
    eavesdropping_suspected = qber > qber_threshold

    # In a full protocol, error correction & privacy amplification happen next;
    # here we return Alice's sifted bits as the candidate shared key if safe.
    final_key = [] if eavesdropping_suspected else sifted_alice.copy()

    return {
        "sifted_length": len(sifted_alice),
        "mismatches": mismatches,
        "qber": qber,
        "eavesdropping_suspected": eavesdropping_suspected,
        "final_key": final_key,
    }