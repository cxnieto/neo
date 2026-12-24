"""Does NEO pick the right action? Compares the rules with the trained router, using evalgate.

    python evals/routing.py                 rules against evals/routing_baseline.json
    python evals/routing.py --router        also trains the router and compares it with the rules
    python evals/routing.py --own           uses your own recorded phrases (neo.bench) in place of the test set
    python evals/routing.py --save          writes the rules as the new baseline

Exit code 1 if something is significantly worse. The phrases of evals/phrases.jsonl are never used to train.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

from evalgate.report import summarize, text  # noqa: E402
from evalgate.runner import Reply, run  # noqa: E402
from evalgate.suite import Case, Suite  # noqa: E402

from neo.brain import intents, router  # noqa: E402

BASELINE = HERE / "routing_baseline.json"


def suite(own: bool) -> Suite:
    path = router.PHRASES.with_name("bench.jsonl") if own else HERE / "phrases.jsonl"
    rows = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    rows = [r for r in rows if r["intent"] not in ("agenda", "documents")]
    cases = [Case(str(i), {"text": r["text"], "want": r["intent"]}, (r["intent"],)) for i, r in enumerate(rows)]
    return Suite("neo-routing", {"phrase": "{{text}}"}, cases, [("equals", "{{want}}")])


def model(name: str, decide):
    def call(messages, *_args) -> Reply:
        return Reply(router.label(decide(messages[-1]["content"])), 0.0, 0)

    call.name = name
    return call


def show(name: str, result: dict, cases: list[Case]) -> None:
    replies = [(c.vars, r["samples"][0]["reply"]) for c, r in zip(cases, result["cases"], strict=True)]
    right = sum(v["want"] == got for v, got in replies)
    wrong = [(v["text"], got) for v, got in replies if got not in (v["want"], "other")]
    asked = sum(got == "other" for _, got in replies)
    print(f"{name}: {right}/{len(replies)} right, {len(wrong)} wrong actions, {asked} left to the LLM")
    for phrase, got in wrong:
        print(f"    {phrase} -> {got}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ("--router", "--own", "--save"):
        parser.add_argument(flag, action="store_true")
    ns = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    s = suite(ns.own)
    rules = run(s, "phrase", model("rules", intents.parse))
    show("rules", rules, s.cases)
    if ns.save:
        BASELINE.write_text(json.dumps(rules, ensure_ascii=False, indent=1) + "\n", "utf-8")
        return 0
    pairs = [] if ns.own else [(json.loads(BASELINE.read_text("utf-8")), rules)]
    if ns.router:
        from intent_router import Router
        from intent_router.embed import E5

        path = Path(tempfile.mkdtemp()) / "router.npz"
        print(router.train(path))
        trained = router.IntentRouter(Router.load(path, E5()))
        found = run(s, "phrase", model("router", lambda t: trained.decide(t, intents.parse(t))[0]))
        show("router", found, s.cases)
        pairs.append((rules, found))
    verdicts = []
    for base, candidate in pairs:
        print("\n" + text(base, candidate))
        verdicts.append(summarize(base, candidate)[0].verdict())
    return int("worse" in verdicts)


if __name__ == "__main__":
    raise SystemExit(main())
