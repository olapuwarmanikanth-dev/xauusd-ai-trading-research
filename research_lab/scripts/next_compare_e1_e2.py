"""E1 (baseline) vs E2 (corrected execution) trade-level reconciliation. Prints the comparison and writes
reports/next_improvement_phase/execution_fix/e1_vs_e2_trades.csv (outer join on entry minute | strategy | side)."""
import pandas as pd, json, sys
a=pd.read_csv("reports/next_improvement_phase/experiments/E1_baseline/report/replay_trades.csv")
b=pd.read_csv("reports/next_improvement_phase/experiments/E2_corrected_execution/report/replay_trades.csv")
for d in (a,b): d["k"]=d.entry_utc.str[:16]+"|"+d.strategy+"|"+d.side
m=a.merge(b,on="k",how="outer",suffixes=("_1","_2"),indicator=True)
print(m._merge.value_counts())
both=m[m._merge=="both"]
print("same trades: E1 pnl",both.pnl_usd_1.sum().round(2),"E2 pnl",both.pnl_usd_2.sum().round(2), "exit differ",(both.reason_1!=both.reason_2).sum())
print("E1-only pnl",m[m._merge=="left_only"].pnl_usd_1.sum().round(2),"E2-only pnl",m[m._merge=="right_only"].pnl_usd_2.sum().round(2))
g=both[both.reason_1!=both.reason_2]; print(g.groupby(["reason_1","reason_2"]).agg(n=("k","size"),p1=("pnl_usd_1","sum"),p2=("pnl_usd_2","sum")).round(2))
for d,n in ((a,"E1"),(b,"E2")):
    d["y"]=d.entry_utc.str[:4]; print(n, d.groupby("y").pnl_usd.sum().round(0).to_dict())
lo=m[m._merge=="left_only"]; lo["y"]=lo.entry_utc_1.str[:4]
print("E1-only by year", lo.groupby("y").pnl_usd_1.agg(["size","sum"]).round(0).to_dict())
ro=m[m._merge=="right_only"]; ro["y"]=ro.entry_utc_2.str[:4]
print("E2-only by year", ro.groupby("y").pnl_usd_2.agg(["size","sum"]).round(0).to_dict())
print("E1 top10 in E2?", a.nlargest(10,"pnl_usd").k.isin(b.k).sum())
print(a.nlargest(10,"pnl_usd")[["k","pnl_usd"]].assign(inE2=lambda x:x.k.isin(b.k)).to_string())
s1=json.load(open("../XAUUSD_AI_RESEARCH/reports/historical_agent_replay_500/replay_summary.json"))
s2=json.load(open("reports/next_improvement_phase/experiments/E2_corrected_execution/report/replay_summary.json"))
for s,n in ((s1,"E1"),(s2,"E2")):
    q={}
    for h in s["health"]: q.setdefault(h["strategy"],h["state"]+" "+h["added_utc"][:10])
    print(n,"health first non-active:",len(q))
import os; os.makedirs("reports/next_improvement_phase/execution_fix", exist_ok=True)
m.to_csv("reports/next_improvement_phase/execution_fix/e1_vs_e2_trades.csv", index=False)
