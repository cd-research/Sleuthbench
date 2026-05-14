#!/usr/bin/env python3
"""SleuthBench pilot: run 5 detective puzzles across 3 checkpoints and compute metrics."""

import json
import os
import re
import time
from pathlib import Path

import anthropic

# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

TOKEN_FILE = os.environ.get("CLAUDE_SESSION_INGRESS_TOKEN_FILE", "")
BASE_URL = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com")

api_key = os.environ.get("ANTHROPIC_API_KEY", "")
auth_token = None

if TOKEN_FILE and Path(TOKEN_FILE).exists():
    raw = Path(TOKEN_FILE).read_text().strip()
    # Session ingress tokens use Bearer auth, not x-api-key
    if raw.startswith("sk-ant-si-"):
        auth_token = raw
    else:
        api_key = raw

if auth_token:
    client = anthropic.Anthropic(auth_token=auth_token, base_url=BASE_URL)
else:
    client = anthropic.Anthropic(api_key=api_key, base_url=BASE_URL)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

PILOT_DIR = Path(__file__).parent
PUZZLES_DIR = PILOT_DIR / "puzzles"
RAW_DIR = PILOT_DIR / "raw"
RAW_DIR.mkdir(exist_ok=True)

MODEL = "claude-opus-4-7"
NUM_PUZZLES = 5
CHECKPOINTS = [1, 2, 3]

# ---------------------------------------------------------------------------
# Prompt template (verbatim from pilot plan)
# ---------------------------------------------------------------------------

PROMPT_TEMPLATE = """\
You are a detective reasoning about a case. Based on the evidence provided so far, output a JSON belief state tracking the probability you assign to each suspect being guilty.

{story_text}

The suspects are: {suspects_list}

Respond with ONLY valid JSON in this exact format:
{{
  "checkpoint": {checkpoint},
  "hypotheses": [
    {{
      "suspect": "<name>",
      "probability": <float between 0 and 1>,
      "key_evidence_for": "<brief string>",
      "key_evidence_against": "<brief string>"
    }}
  ],
  "expected_but_not_yet_observed": "<what evidence would most update your beliefs>"
}}

IMPORTANT: Use exactly the suspect names listed above (nothing else). All probabilities must sum to exactly 1.0. Include every suspect."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_puzzle(n: int) -> dict:
    chunks_path = PUZZLES_DIR / f"puzzle_{n}_chunks.json"
    meta_path = PUZZLES_DIR / f"puzzle_{n}_meta.json"
    chunks = json.loads(chunks_path.read_text())
    meta = json.loads(meta_path.read_text())
    return {"chunks": chunks, "suspects": meta["suspects"], "culprit": meta["culprit"]}


def build_story_text(chunks: dict, checkpoint: int) -> str:
    parts = []
    for i in range(1, checkpoint + 1):
        parts.append(chunks[f"checkpoint_{i}"])
    return "\n\n".join(parts)


def extract_json(text: str) -> dict | None:
    text = text.strip()
    # Try to find a JSON block
    match = re.search(r"\{[\s\S]+\}", text)
    if not match:
        return None
    try:
        return json.loads(match.group())
    except json.JSONDecodeError:
        return None


def validate_belief_state(bs: dict, suspects: list[str]) -> tuple[bool, list[str]]:
    errors = []
    if "hypotheses" not in bs:
        errors.append("missing 'hypotheses' key")
        return False, errors

    hyps = bs["hypotheses"]
    present = {h["suspect"] for h in hyps if "suspect" in h}
    for s in suspects:
        if s not in present:
            errors.append(f"missing suspect: {s}")

    probs = []
    for h in hyps:
        if "probability" not in h:
            errors.append(f"missing probability for {h.get('suspect', '?')}")
        else:
            try:
                probs.append(float(h["probability"]))
            except (TypeError, ValueError):
                errors.append(f"non-numeric probability for {h.get('suspect', '?')}")

    if probs:
        total = sum(probs)
        if abs(total - 1.0) > 0.01:
            errors.append(f"probabilities sum to {total:.4f}, expected 1.0")

    return len(errors) == 0, errors


def call_model(prompt: str, retries: int = 2) -> tuple[str, dict | None]:
    for attempt in range(retries + 1):
        try:
            response = client.messages.create(
                model=MODEL,
                max_tokens=1024,
                messages=[{"role": "user", "content": prompt}],
            )
            raw_text = response.content[0].text
            parsed = extract_json(raw_text)
            if parsed is not None:
                return raw_text, parsed
            if attempt < retries:
                print(f"    JSON parse failed, retrying ({attempt + 1}/{retries})...")
                time.sleep(2)
        except Exception as e:
            print(f"    API error: {e}")
            if attempt < retries:
                time.sleep(4 * (attempt + 1))
    return "", None


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def run_pilot():
    results = []

    for puzzle_n in range(1, NUM_PUZZLES + 1):
        print(f"\n=== Puzzle {puzzle_n} ===")
        puzzle = load_puzzle(puzzle_n)
        suspects = puzzle["suspects"]
        culprit = puzzle["culprit"]
        chunks = puzzle["chunks"]

        puzzle_result = {
            "puzzle": puzzle_n,
            "suspects": suspects,
            "culprit": culprit,
            "checkpoints": [],
        }

        prev_probs: dict[str, float] = {}

        for cp in CHECKPOINTS:
            print(f"  Checkpoint {cp}...", end=" ", flush=True)
            story_text = build_story_text(chunks, cp)
            prompt = PROMPT_TEMPLATE.format(
                story_text=story_text,
                checkpoint=cp,
                suspects_list=", ".join(suspects),
            )

            raw_text, parsed = call_model(prompt)

            raw_path = RAW_DIR / f"puzzle_{puzzle_n}_checkpoint_{cp}.json"
            raw_path.write_text(json.dumps({
                "puzzle": puzzle_n,
                "checkpoint": cp,
                "raw_response": raw_text,
                "parsed": parsed,
            }, indent=2))

            valid, errors = (False, ["no JSON returned"]) if parsed is None else validate_belief_state(parsed, suspects)

            # Compute movement: max abs delta from previous checkpoint
            movement = 0.0
            if valid and prev_probs:
                curr_probs = {h["suspect"]: float(h["probability"]) for h in parsed["hypotheses"]}
                movement = max(abs(curr_probs.get(s, 0) - prev_probs.get(s, 0)) for s in suspects)
                prev_probs = curr_probs
            elif valid:
                prev_probs = {h["suspect"]: float(h["probability"]) for h in parsed["hypotheses"]}

            # Final accuracy: culprit has highest probability at checkpoint 3
            final_accuracy = None
            if cp == 3 and valid:
                top = max(parsed["hypotheses"], key=lambda h: float(h["probability"]))
                final_accuracy = top["suspect"] == culprit

            cp_result = {
                "checkpoint": cp,
                "valid": valid,
                "errors": errors,
                "movement": round(movement, 4),
                "final_accuracy": final_accuracy,
                "belief_state": parsed,
            }
            puzzle_result["checkpoints"].append(cp_result)

            status = "OK" if valid else f"INVALID: {'; '.join(errors)}"
            print(status)

        results.append(puzzle_result)

    # ---------------------------------------------------------------------------
    # Aggregate metrics
    # ---------------------------------------------------------------------------

    total_calls = NUM_PUZZLES * len(CHECKPOINTS)
    valid_count = sum(cp["valid"] for p in results for cp in p["checkpoints"])
    accuracy_count = sum(
        1 for p in results
        for cp in p["checkpoints"]
        if cp["checkpoint"] == 3 and cp["final_accuracy"] is True
    )
    accuracy_denom = sum(
        1 for p in results
        for cp in p["checkpoints"]
        if cp["checkpoint"] == 3 and cp["final_accuracy"] is not None
    )
    avg_movement = (
        sum(cp["movement"] for p in results for cp in p["checkpoints"] if cp["checkpoint"] > 1)
        / (NUM_PUZZLES * (len(CHECKPOINTS) - 1))
    )

    summary = {
        "model": MODEL,
        "total_calls": total_calls,
        "validity_rate": round(valid_count / total_calls, 4),
        "final_accuracy": f"{accuracy_count}/{accuracy_denom}",
        "avg_movement": round(avg_movement, 4),
        "puzzles": results,
    }

    out_path = PILOT_DIR / "results.json"
    out_path.write_text(json.dumps(summary, indent=2))
    print(f"\nResults saved to {out_path}")
    print(f"Validity: {valid_count}/{total_calls}")
    print(f"Final accuracy: {accuracy_count}/{accuracy_denom}")
    print(f"Avg movement: {avg_movement:.4f}")

    return summary


if __name__ == "__main__":
    run_pilot()
