def sift_keys(alice_bits, alice_bases, bob_bases, bob_results):
    """
    Filters bits to indices where photons were received and Alice & Bob
    used matching measurement bases.
    """
    sifted_alice = []
    sifted_bob = []
    matched_indices = []

    for idx, (a_bit, a_base, b_base, b_bit) in enumerate(
        zip(alice_bits, alice_bases, bob_bases, bob_results)
    ):
        if b_bit is not None and a_base == b_base:
            sifted_alice.append(a_bit)
            sifted_bob.append(b_bit)
            matched_indices.append(idx)

    return sifted_alice, sifted_bob, matched_indices