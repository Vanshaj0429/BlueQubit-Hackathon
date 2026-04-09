# Peaked Circuit Solver 🏔️

Classical solutions to the **BlueQubit Peaked Circuit Challenge**, competed across:

- **MIT iQuHACK 2026** — BlueQubit Peaked Circuit Challenge — 🏅 **30th place globally**
- **Yale Peaked Quantum Hackathon 2026** — BlueQubit Peaked Circuit Challenge — 🏅 **5th place globally**, P1–P9 solved

---

## What is a peaked circuit?

A peaked circuit is a quantum circuit engineered so that one specific bitstring appears with anomalously high probability when measured — the "peak." All other bitstrings are close to uniformly distributed. The challenge is to find this bitstring classically.

```
Ideal output distribution

Probability
    │
0.3 │         ▓▓
    │         ▓▓
    │      ▓▓ ▓▓ ▓▓
0.0 │▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒
    └─────────────────────── bitstrings
              ↑
           peak
```

This is hard because:
- Exact simulation needs 2ⁿ memory — a petabyte for 56 qubits
- The circuits are deliberately obfuscated with redundant gates
- Standard MPS simulation fails due to high entanglement at large depth

---

## Problems

| # | Name | Qubits | Method | Confidence |
|---|------|--------|--------|------------|
| P1 | Little Dimple | 4 | Statevector | 100% |
| P2 | Small Bump | 12 | Statevector | 100% |
| P3 | Tiny Ripple | 30 | MPS | ~10% |
| P4 | Gentle Mound | 40 | MPS (BD=64) | ~22% |
| P5 | Soft Rise | 50 | **PyZX + L3 + MPS** | 30% |
| P6 | Low Hill | 60 | Approximate Transpilation | ~99% |
| P7 | Rolling Ridge | 42 | Graph Decomposition | ~41% |
| P8 | Bold Peak | 58 | **PyZX + L3 + MPS** | 31% |
| P9 | Grand Summit | 69 | **PyZX + L3 + MPS** | 29% |
| P10 | Eternal Mountain | 56 | *(unsolved — no team cracked it)* | — |

---

## The main result — PyZX + Qiskit L3 + MPS

The core discovery for P5, P8, and P9 was a three-stage pipeline that turns an apparently intractable circuit into a trivial one:

```
Original circuit
 depth 29–133, 50–69 qubits
        │
        ▼  PyZX clifford_simp
        │  Cancels obfuscating Clifford gates using ZX-calculus
        │  rewriting rules (~15–90 seconds)
        │
        ▼  Qiskit Level 3 transpile
        │  Prunes all remaining gates that don't affect measurement
        │
        ▼
Collapsed circuit           depth 6–10 ✨
        │
        ▼  Qiskit Aer MPS (bond dim 128)
        │
        ▼
Peak bitstring              ~30% confidence, found in < 2 seconds
```

### Why it works

Peaked circuits are constructed by composing a simple "peak" unitary with random-looking Clifford obfuscation layers. PyZX's `clifford_simp` implements the ZX-calculus spider fusion and local complementation rules, which algebraically cancel these layers. The Qiskit Level 3 transpiler then eliminates any remaining redundancy by optimising with the measurement basis in mind.

The key result is the depth collapse:

| Circuit | Before | After | Time to solve |
|---------|--------|-------|---------------|
| P5 (50q) | depth 29 | **depth 6** | 2s |
| P8 (58q) | depth 93 | **depth 6** | 2s |
| P9 (69q) | depth 133 | **depth 10** | 3s |

---

## Other methods

### P1, P2 — Statevector
Small enough for exact simulation. Qiskit Aer's statevector backend holds the full 2ⁿ state in memory.

### P3, P4 — Local MPS
Too large for statevector but low enough entanglement for Matrix Product State simulation. Bond dimension 64 is sufficient at these sizes.

### P6 — Approximate transpilation
PyZX does not simplify P6 — `clifford_simp` leaves the depth unchanged. Instead, setting `approximation_degree=0.99` in Qiskit's transpiler allows small gate approximations that happen to expose the peak, collapsing it to a nearly deterministic output (~99% confidence).

### P7 — Graph decomposition
The qubit interaction graph of P7 splits into two disconnected components. Each component is simulated independently using MPS, then the bitstrings are concatenated in qubit order. This is exact — no approximation.

### P10 — Eternal Mountain (unsolved)
P10 has no exploitable Clifford structure (PyZX leaves it at depth 113), its entanglement is too high for MPS at any practical bond dimension (tested up to BD=128, completely flat distribution), and it does not decompose into independent components. During the competition no team solved it. The correct approach is a Tensor Network Operator (TNO) method that splits the circuit at its center and iteratively absorbs gate layers from both sides — but this requires ~70 minutes on an A100 GPU.

---

## Results

```
P1  1001
P2  111010100110
P3  000110111010100110100001111100
P4  0000111011000010110110011000010111001000
P5  10011000011001010100101101101010000010110011011000
P6  111011000000000001110101110001101001111011100010100101001101
P7  101101010100001000100011001011101011000100
P8  0111001100010011111101000101001010100010110010000010000000
P9  010001110101001111111110011111111111000010000000111101010111011100011
P10 (unsolved)
```

Full results with confidence values: [`results/solutions.json`](results/solutions.json)

---

## Setup

```bash
# Create environment (conda/mamba recommended)
mamba create -n peaked python=3.11 -c conda-forge
mamba activate peaked
mamba install -c conda-forge numpy scipy networkx -y

# Install solvers
pip install pyzx qiskit qiskit-aer

# Run on any circuit
python solutions/solver.py circuits/P8_bold_peak.qasm

# Or with custom settings
python solutions/solver.py circuits/P9_grand_summit.qasm --shots 5000 --bond_dim 128
```

---

## Repository structure

```
peaked-circuit-solver/
├── solutions/
│   └── solver.py          # All strategies in one file — auto-selects method
├── circuits/              # QASM files (P1–P10)
└── results/
    └── solutions.json     # Confirmed bitstrings and metadata
```

---

## Notes

The PyZX + Qiskit L3 + MPS pipeline is adapted from [Tan Jun Liang's (poig) MIT iQuHACK 2026 solution](https://github.com/poig/iQuHack/tree/main/iquhack2026/2026-Blue-qubit), which demonstrated that `clifford_simp` collapses the obfuscation layers in these circuits. The approach was studied and extended to P8 and P9 for the Yale hackathon.

P10 analysis and the TNO unswapping approach referenced from David Kremer (IBM Research) via the [Quantum Advantage Tracker](https://github.com/quantum-advantage-tracker/quantum-advantage-tracker.github.io/issues/106).
