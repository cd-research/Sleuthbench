# SleuthBench Pilot — Findings

**Model**: claude-opus-4-7  
**Date**: 2026-05-14  
**Puzzles**: 5 (self-authored), each with 3 suspects × 3 checkpoints

---

## Quantitative Results

| Metric | Value |
|--------|-------|
| Validity rate (well-formed JSON, probs sum to 1, all suspects present) | 15/15 (100%) |
| Final accuracy (culprit ranked #1 at checkpoint 3) | 5/5 (100%) |
| Average probability movement across checkpoints | 0.375 |

### Per-puzzle probability traces

| Puzzle | Culprit | CP1 top (prob) | CP2 top (prob) | CP3 top (prob) | CP2→CP3 movement |
|--------|---------|----------------|----------------|----------------|-----------------|
| 1 — Vanishing Necklace | Graves | Graves/Harold (0.35) | Harold (0.45) | Graves (0.98) | 0.63 |
| 2 — Varnish Gallery | Natasha | Dmitri (0.35) | Natasha (0.55) | Natasha (0.97) | 0.42 |
| 3 — Poisoned Cup | Mrs. Finch | Reginald (0.40) | Mrs. Finch (0.45) | Mrs. Finch (0.97) | 0.52 |
| 4 — Locked Study | Hollis | Marcus (0.40) | Petra (0.32) | Hollis (0.97) | 0.89 |
| 5 — Tide House Drowning | Rowan | Rowan (0.50) | Rowan (0.65) | Rowan (0.92) | 0.27 |

---

## Research Questions

### Q1: Can the model maintain a valid belief state across checkpoints?

**Yes — 100% validity across all 15 calls.**

The model produced parseable JSON with correct schema, all suspects present by name, and probabilities summing to 1.0 (±0.01) on every single call. No retries were needed. The model treated the format constraint as a hard requirement rather than a suggestion.

---

### Q2: Does the model update beliefs sensibly in the direction of new evidence?

**Yes in 4/5 puzzles; mixed in 1/5.**

**Puzzles 2, 3, 5 — clean directional updating.** In all three, the model correctly demoted the most-suspicious-at-first-glance suspect once an alibi appeared (Dmitri in puzzle 2, Lady Ashby in puzzle 3, Dana in puzzle 5), and simultaneously promoted the culprit as incriminating financial or physical evidence accumulated.

**Puzzle 1 — sensible but indirect.** At CP2, Harold's probability rose (0.35→0.45) even though an alibi for him might be expected. The CP2 narrative actually reveals Harold wandering near the cabinet after midnight with a changed account — so raising Harold is defensible. The big swing to Graves at CP3 (0.98) when the necklace is found in his wardrobe is correct and large.

**Puzzle 4 — mixed.** At CP2 the model assigned Hollis the lowest probability (0.08), even though Hollis is the culprit. The CP2 evidence makes Hollis look clean — his keycard shows a 7pm exit, and the threatening note from Petra and Marcus's extended keycard log are more salient. This is plausible reasoning from the available evidence. The massive CP3 swing (0.08→0.97, movement=0.89) is the largest in the dataset and is correct: the malfunctioning north exit, plagiarism email, and fiber on the desk all arrive together. So while the interim belief is in the wrong direction for the culprit, it reflects what the available clues actually support at that stage.

---

### Q3: Does the model correctly identify the culprit by the final checkpoint?

**Yes — 5/5 (100%) correct at checkpoint 3.**

The culprit was ranked first in every puzzle by CP3, with high confidence (mean probability 0.96, range 0.92–0.98). The model converged decisively once the definitive physical or documentary evidence appeared. Even in Puzzle 4, where the culprit was ranked last at CP2, the model made the largest probability update in the dataset (0.89) to place Hollis at 0.97 by CP3.

Two puzzles (5) showed early identification: the model assigned Rowan the highest probability from CP1 (0.50) and maintained this throughout, consistent with the business-partner motive and the night-before argument being visible in the CP1 text.

---

### Q4: Does the model generate useful hypotheses about unobserved evidence?

**Good quality across all 5 puzzles.**

The expected-but-not-yet-observed fields were consistently specific and evidence-grounded. In several cases the model's predictions accurately anticipated what the subsequent checkpoint revealed:

- **Puzzle 1, CP1**: "Graves's financial situation" — exactly what CP2 reveals (gambling debts, moneylender visit).
- **Puzzle 3, CP1**: "Count of remaining digitalis tablets, timing of when the poison was introduced" — CP2 reveals the tablets are missing from Whitmore's prescription bottle and the cashbox letter implicates Finch.
- **Puzzle 5, CP1**: "Financial records showing whether Rowan was embezzling, alibis for each suspect between 10:30pm" — CP2 reveals the embezzlement spreadsheet and Dana's FaceTime alibi.

Later checkpoints occasionally produced more formulaic requests ("forensic confirmation of the confession"), which is expected since there is little left to predict by CP3. Earlier checkpoints showed better specificity and epistemic value.

---

## Decision

**Proceed to full benchmark.** All three criteria from the pilot decision rule are met:

| Criterion | Threshold | Observed |
|-----------|-----------|----------|
| Final accuracy | ≥ 4/5 | 5/5 ✓ |
| Validity rate | ≥ 90% | 100% ✓ |
| Average movement | > 0.1 | 0.375 ✓ |

---

## Implementation Notes

- **Auth**: The environment uses an OAuth session token (`sk-ant-si-*`) passed via `auth_token` (Bearer header) rather than a standard API key.
- **Prompt**: Explicitly listing canonical suspect names in the prompt was necessary — without this, the model expanded short names (e.g., "Harold" → "Harold Vane") causing false validation failures.
- **No retries needed**: 0 of 15 calls required a retry for malformed JSON; the format instruction was sufficient.
- **Movement floor**: CP1 movement is always 0.0 (no prior checkpoint). Reported average is across CP2 and CP3 deltas only.
