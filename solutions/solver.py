"""
Peaked Circuit Solver
=====================
A unified solver for BlueQubit's peaked circuit challenges.

Three strategies are tried in order based on circuit size and structure:
  1. Statevector (exact, ≤24 qubits)
  2. PyZX + Qiskit L3 + MPS (works when circuit has hidden Clifford structure)
  3. Local MPS (fallback for moderate entanglement)

Usage:
    python solver.py path/to/circuit.qasm
    python solver.py path/to/circuit.qasm --shots 5000 --bond_dim 128
"""

import argparse
import time

import pyzx as zx
from qiskit import QuantumCircuit, transpile, qasm2
from qiskit_aer import AerSimulator


# ── Statevector (P1, P2) ─────────────────────────────────────────────────────

def solve_statevector(qc: QuantumCircuit, shots: int = 5000) -> dict:
    qc = qc.copy()
    qc.measure_all()
    sim = AerSimulator(method="statevector")
    counts = sim.run(transpile(qc, sim), shots=shots).result().get_counts()
    return _result(counts, shots)


# ── PyZX + Qiskit L3 + MPS (P5, P8, P9) ─────────────────────────────────────

def solve_pyzx_mps(qc: QuantumCircuit, shots: int = 5000, bond_dim: int = 128) -> dict:
    """
    Inspired by Tan Jun Liang's MIT iQuHACK 2026 solution
    (https://github.com/poig/iQuHack), which demonstrated that
    clifford_simp collapses the obfuscation layers in these circuits.

    Peaked circuits are built by wrapping a simple peaked unitary inside
    layers of Clifford-like obfuscation. PyZX's clifford_simp implements
    ZX-calculus rewriting rules that algebraically cancel these gates.
    Qiskit's Level 3 transpiler then prunes the remainder.

    The result: circuits that look deep (depth 93-133) collapse to depth 6-10,
    making MPS simulation trivial.

    Depth reductions observed:
        P5  50q: depth 29  → 6   (~30% peak confidence)
        P8  58q: depth 93  → 6   (~31% peak confidence)
        P9  69q: depth 133 → 10  (~29% peak confidence)
    """
    # Step 1 — PyZX simplification
    t0 = time.time()
    qasm_str = qasm2.dumps(qc)
    g = zx.Circuit.from_qasm(qasm_str).to_graph()
    zx.simplify.clifford_simp(g)
    circ_reduced = zx.extract_circuit(g)
    qasm_opt = circ_reduced.to_qasm()
    print(f"  PyZX clifford_simp: {time.time()-t0:.1f}s")

    # Step 2 — Qiskit L3 transpile
    t0 = time.time()
    qc_opt = QuantumCircuit.from_qasm_str(qasm_opt)
    qc_opt.measure_all()
    qc_t = transpile(qc_opt, basis_gates=["u3", "cx"], optimization_level=3)
    print(f"  Qiskit L3 transpile: depth={qc_t.depth()}, size={qc_t.size()} ({time.time()-t0:.1f}s)")

    # Step 3 — MPS simulation
    t0 = time.time()
    sim = AerSimulator(
        method="matrix_product_state",
        matrix_product_state_max_bond_dimension=bond_dim,
    )
    counts = sim.run(qc_t, shots=shots).result().get_counts()
    print(f"  MPS simulation: {time.time()-t0:.1f}s")

    return _result(counts, shots)


# ── Local MPS (P3, P4) ───────────────────────────────────────────────────────

def solve_mps(qc: QuantumCircuit, shots: int = 5000, bond_dim: int = 64) -> dict:
    qc = qc.copy()
    qc.measure_all()
    sim = AerSimulator(
        method="matrix_product_state",
        matrix_product_state_max_bond_dimension=bond_dim,
    )
    counts = sim.run(transpile(qc, sim), shots=shots).result().get_counts()
    return _result(counts, shots)


# ── Approximate transpilation (P6) ───────────────────────────────────────────

def solve_approx(qc: QuantumCircuit, shots: int = 5000, bond_dim: int = 128,
                 approximation_degree: float = 0.99) -> dict:
    """
    P6 does not collapse under PyZX. Instead, allowing a small numerical
    approximation in gate synthesis (approximation_degree=0.99) exposes the peak.
    """
    qc = qc.copy()
    qc.measure_all()
    qc_t = transpile(
        qc,
        basis_gates=["u3", "cx"],
        optimization_level=3,
        approximation_degree=approximation_degree,
    )
    print(f"  Approx transpile: depth={qc_t.depth()}, size={qc_t.size()}")
    sim = AerSimulator(
        method="matrix_product_state",
        matrix_product_state_max_bond_dimension=bond_dim,
    )
    counts = sim.run(qc_t, shots=shots).result().get_counts()
    return _result(counts, shots)


# ── Graph decomposition (P7) ─────────────────────────────────────────────────

def solve_factoring(qc: QuantumCircuit, shots: int = 2000, bond_dim: int = 512) -> dict:
    """
    When the qubit interaction graph is disconnected, each component can be
    simulated independently. The final bitstring is assembled from the peaks
    of each component.
    """
    import networkx as nx

    n = qc.num_qubits
    G = nx.Graph()
    G.add_nodes_from(range(n))
    for instr in qc.data:
        if len(instr.qubits) == 2:
            q1 = qc.find_bit(instr.qubits[0]).index
            q2 = qc.find_bit(instr.qubits[1]).index
            G.add_edge(q1, q2)

    comps = list(nx.connected_components(G))
    print(f"  Components: {len(comps)}, sizes: {sorted([len(c) for c in comps], reverse=True)}")

    qubit_map = {}
    for c_idx, comp in enumerate(comps):
        for rel_idx, abs_idx in enumerate(sorted(comp)):
            qubit_map[abs_idx] = (c_idx, rel_idx)

    sub_circs = [QuantumCircuit(len(c)) for c in comps]
    for instr in qc.data:
        q_indices = [qc.find_bit(q).index for q in instr.qubits]
        c_idx = qubit_map[q_indices[0]][0]
        rel_indices = [qubit_map[q][1] for q in q_indices]
        sub_circs[c_idx].append(instr.operation, rel_indices)

    sim = AerSimulator(
        method="matrix_product_state",
        matrix_product_state_max_bond_dimension=bond_dim,
    )
    comp_winners = []
    for i, (sub_qc, comp) in enumerate(zip(sub_circs, comps)):
        sub_qc.measure_all()
        counts = sim.run(transpile(sub_qc, sim), shots=shots).result().get_counts()
        winner = max(counts, key=counts.get)
        print(f"  Component {i} ({len(comp)}q): {winner} ({100*counts[winner]/shots:.0f}%)")
        comp_winners.append(winner)

    final_bits = ["?"] * n
    for abs_idx in range(n):
        c_idx, rel_idx = qubit_map[abs_idx]
        comp_size = len(comps[c_idx])
        final_bits[abs_idx] = comp_winners[c_idx][comp_size - 1 - rel_idx]

    bitstring = "".join(reversed(final_bits))
    return {"bitstring": bitstring, "confidence": None}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _result(counts: dict, shots: int) -> dict:
    sc = sorted(counts.items(), key=lambda x: -x[1])
    peak_bs = sc[0][0].replace(" ", "")
    peak_conf = 100 * sc[0][1] / shots
    print(f"  Top 5:")
    for bs, cnt in sc[:5]:
        print(f"    {bs.replace(' ','')}  {100*cnt/shots:.2f}%")
    return {"bitstring": peak_bs, "confidence": round(peak_conf, 2)}


def auto_solve(qasm_path: str, shots: int = 5000, bond_dim: int = 128) -> str:
    """
    Automatically pick a strategy based on qubit count,
    trying PyZX pipeline first for mid-sized circuits.
    """
    qc = QuantumCircuit.from_qasm_file(qasm_path)
    n = qc.num_qubits
    print(f"\nCircuit: {n}q  depth={qc.depth()}  size={qc.size()}")

    if n <= 24:
        print("Strategy: Statevector (exact)")
        result = solve_statevector(qc, shots)
    elif n <= 128:
        print("Strategy: PyZX + Qiskit L3 + MPS")
        result = solve_pyzx_mps(qc, shots, bond_dim)
        # If peak is weak, try plain MPS as fallback
        if result["confidence"] is not None and result["confidence"] < 5.0:
            print("  Weak peak — falling back to plain MPS")
            result = solve_mps(qc, shots, bond_dim)
    else:
        print("Strategy: MPS")
        result = solve_mps(qc, shots, bond_dim)

    print(f"\n🏆 Bitstring : {result['bitstring']}")
    if result["confidence"]:
        print(f"   Confidence : {result['confidence']}%")
    return result["bitstring"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Peaked circuit solver")
    parser.add_argument("qasm", help="Path to QASM file")
    parser.add_argument("--shots", type=int, default=5000)
    parser.add_argument("--bond_dim", type=int, default=128)
    args = parser.parse_args()
    auto_solve(args.qasm, args.shots, args.bond_dim)
