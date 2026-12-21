"""Recompute the published launch scores using only the Python standard library."""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify import event_score


def measure(clips, setup, tolerance, include_missing):
    hits = predicted = labeled = used = 0
    for clip in clips:
        times = clip[setup]
        if times is None and not include_missing:
            continue
        # Two videos can name the same team and use the same local times.
        # Match each clip independently, then pool raw counts.
        def events(seconds):
            return [dict(team=clip["team"], time=t) for t in seconds]
        pred, ref = events(times or []), events(clip["reference"])
        hits += event_score(pred, ref, tolerance)[0]
        predicted += len(pred)
        labeled += len(ref)
        used += 1
    return used, hits, predicted, labeled


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ms", type=float, default=34, help="Launch tolerance in milliseconds")
    args = parser.parse_args()
    clips = json.loads(Path(__file__).with_name("launches-v0.3.0.json").read_text(encoding="utf-8"))
    print(f"Same team, same clip, one-to-one within {args.ms:g} ms")
    print("Setup        Clips  Hits  Pred  Ref   Precision  Recall    F1")
    for setup in ("manual", "suggested", "together"):
        for include_missing in ([True] if setup == "manual" else [False, True]):
            n, h, p, r = measure(clips, setup, args.ms / 1000, include_missing)
            print(f"{setup:12} {n:4} {h:5} {p:5} {r:4} {h/p:10.2%} {h/r:8.2%} {2*h/(p+r):8.2%}")


if __name__ == "__main__":
    main()
