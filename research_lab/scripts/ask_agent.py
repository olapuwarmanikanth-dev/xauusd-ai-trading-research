"""Ask the local AI agent a question WITH the agent's knowledge (knowledge/TESTED_IDEAS.md) as context.
Research copy only; read-only; no orders. The answer is advisory: every suggestion is a hypothesis that must be
checked against the registry and pre-registered before any test. Output: reports/agent_answers/<stamp>.md
Usage: python scripts/ask_agent.py "question" """

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from xr import local_ai   # noqa: E402

PROMPT = """You are the research agent of a XAUUSD (gold) PAPER trading system. Below is everything the system has
learned and tested so far. Rules: never suggest weakening risk limits, martingale, averaging down, or anything
already marked REJECTED or FORBIDDEN unless you give a clearly different, testable reason. Prefer ideas marked OPEN
or genuinely new. For each suggestion give: idea, why it could add an edge, how to test it without look-ahead,
and the registry row it is NOT a duplicate of.

=== KNOWLEDGE ===
{kb}
=== QUESTION ===
{q}
=== ANSWER (max 6 numbered suggestions) ==="""


def main(q):
    kb = (ROOT / "knowledge" / "TESTED_IDEAS.md").read_text(encoding="utf-8")
    t0 = time.time()
    ans = local_ai.ask(PROMPT.format(kb=kb, q=q), timeout=900, num_ctx=8192)
    out = ROOT / "reports" / "agent_answers"
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"{time.strftime('%Y%m%d_%H%M%S')}.md"
    body = ans if ans is not None else f"NO ANSWER ({local_ai.LAST_ERROR})"
    f.write_text(f"# Question\n{q}\n\n# Agent answer ({local_ai.MODEL}, {time.time() - t0:.0f}s, context "
                 f"{len(kb)} chars)\n{body}\n", encoding="utf-8")
    print(f)
    print(body)


if __name__ == "__main__":
    main(" ".join(sys.argv[1:]) or "What should we do next to improve trading accuracy?")
