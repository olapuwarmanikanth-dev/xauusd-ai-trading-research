def holm_simple(p):
    items = sorted(p.items(), key=lambda kv: kv[1]); m, out, run = len(items), {}, 0.0
    for i, (k, v) in enumerate(items):
        run = max(run, min(1.0, (m - i) * v)); out[k] = run
    return out
