"""Label gold headlines with the local Ollama model (prereg 743fc0fd). Resumable cache labels.csv. Usage: label.py [limit]"""
import json, re, sys, time, urllib.request
from pathlib import Path
import pandas as pd

OUT = Path(__file__).resolve().parent
DATA = OUT.parents[2] / "data/external/gold_news_sinha"
MODEL, BATCH = "qwen2.5:1.5b", 20
PROMPT = ("You are a gold market analyst. For each numbered news headline, answer whether it is BULLISH, BEARISH or "
          "NEUTRAL for the gold price over the next day. Reply ONLY with lines in the form '<number>: <BULLISH|BEARISH|"
          "NEUTRAL>', one line per headline, no other text.\n\n")


def ask(lines):
    body = json.dumps({"model": MODEL, "prompt": PROMPT + "\n".join(lines), "stream": False,
                       "options": {"temperature": 0, "seed": 7, "num_predict": 12 * len(lines)}}).encode()
    req = urllib.request.Request("http://localhost:11434/api/generate", body, {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=600).read())["response"]


def main():
    d = pd.concat([pd.read_parquet(DATA / "train.parquet"), pd.read_parquet(DATA / "test.parquet")], ignore_index=True)
    d["hid"] = range(len(d))
    lim = int(sys.argv[1]) if len(sys.argv) > 1 else len(d)
    cache = OUT / "labels.csv"
    done = set(pd.read_csv(cache).hid) if cache.exists() else set()
    todo = d[~d.hid.isin(done)].head(max(0, lim - len(done)))
    f = open(cache, "a", encoding="utf-8")
    if not done:
        f.write("hid,llm\n")
    t0 = time.time()
    for i in range(0, len(todo), BATCH):
        b = todo.iloc[i:i + BATCH]
        lines = [f"{k + 1}: {str(n).strip()[:200]}" for k, n in enumerate(b.News)]
        try:
            resp = ask(lines)
        except Exception as e:
            print("ask failed", e, flush=True); time.sleep(5); continue
        got = {int(m.group(1)): m.group(2).upper() for m in re.finditer(r"(\d+)\s*[:.)-]\s*\**\s*(BULLISH|BEARISH|NEUTRAL)", resp, re.I)}
        for k, hid in enumerate(b.hid):
            f.write(f"{hid},{got.get(k + 1, 'NEUTRAL_MISSING')}\n")
        f.flush()
        if (i // BATCH) % 10 == 0:
            print(f"{len(done) + i + len(b)}/{len(d)} {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
