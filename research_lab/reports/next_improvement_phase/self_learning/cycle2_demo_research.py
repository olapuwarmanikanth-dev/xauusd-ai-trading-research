"""DEMONSTRATION (forced, NOT triggered by the pipeline): runs prevention research on the WATCH pattern
REGIME_TRANSITION with the real 2004-2025 history + the 2026 replay forward trades, in a SEPARATE demo ledger, to show
the hypothesis -> research -> decision path end to end. The live pipeline would not research it (not SIGNIFICANT)."""
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from xr.learning import LearningLedger          # noqa: E402
from xr.prevention import EX_ANTE, research_pattern   # noqa: E402
D = Path(__file__).parent
R = D / "cycle2_replay_2026"
H = pd.read_csv(D / "cycle1_trades.csv")
H = H[H.period != "forward"]
F = pd.read_csv(R / "forward_trades_all_signals.csv")
F = F[F.tag.isin(pd.read_csv(R / "scenario_B_10000.csv").tag)]
F["period"] = "forward"
cols = ["period", "entry_utc", "r", "r_stress", "r_BE_1R", "r_WIDE_1_5", "r_DELAY_1BAR", "rs_BE_1R", "rs_WIDE_1_5",
        "rs_DELAY_1BAR"] + [f"f_{x}" for x in EX_ANTE]
T = pd.concat([H[cols], F[cols]], ignore_index=True)
T["entry_utc"] = pd.to_datetime(T.entry_utc, utc=True, format="mixed")
T["outcome"] = np.where(T.r > 0.05, "WIN", np.where(T.r < -0.05, "LOSS", "FLAT"))
for x in EX_ANTE:
    T[f"f_{x}"] = T[f"f_{x}"].astype(str).str.lower().eq("true")
pat = [p for p in json.loads((R / "patterns.json").read_text()) if p["code"] == "REGIME_TRANSITION"][0]
ledf = D / "demo_ledger_cycle2.jsonl"
if ledf.exists():
    ledf.unlink()
led = LearningLedger(ledf)
res = research_pattern(pat, T, led, 6, "2026-12-01 (demo)", len(F) // 30)
res["demo"] = "forced research on a WATCH pattern; not triggered by the pipeline"
(D / "cycle2_demo_research.json").write_text(json.dumps(res, indent=1, default=str))
for s, v in res["solutions"].items():
    print(s, v["status"], v["failed"], "p_raw", v["p_raw"], "p_bonf", v["p_bonferroni"], "fwd", v["forward_mean_delta"],
          {p: v["by_period"][p]["mean_delta"] for p in v["by_period"]}, v["opportunity_cost"], "rand", v["random_pct"])
print({k: v["history"] for k, v in led.state().items()})
print("ledger verify", led.j.verify())
