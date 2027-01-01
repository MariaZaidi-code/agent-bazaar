"""Course-alignment evaluation experiments: repeated trials, uncertainty, sensitivity, calibration."""
from __future__ import annotations

import math
import random
import statistics
from collections.abc import Callable
from typing import Any


def mean_std_ci(values: list[float], confidence: float = 0.95) -> dict[str, float|int|None]:
    n=len(values)
    if n==0: return {"n":0,"mean":None,"std":None,"ci_low":None,"ci_high":None}
    m=statistics.fmean(values)
    s=statistics.pstdev(values) if n==1 else statistics.stdev(values)
    # normal approx for small demo; report n
    z=1.96 if confidence==0.95 else 2.58
    half=z*(s/math.sqrt(n)) if n>1 else 0.0
    return {"n":n,"mean":round(m,6),"std":round(s,6),"ci_low":round(m-half,6),"ci_high":round(m+half,6),"confidence":confidence}

def repeated_trials(run_fn: Callable[[int], dict[str, Any]], trials: int = 5, seed: int = 42) -> dict[str, Any]:
    rng=random.Random(seed)
    rows=[]
    for i in range(trials):
        r=run_fn(rng.randint(0,10**9))
        rows.append(r)
    # aggregate numeric metrics
    keys=sorted({k for r in rows for k,v in r.items() if isinstance(v,(int,float)) and not isinstance(v,bool)})
    agg={k: mean_std_ci([float(r[k]) for r in rows if isinstance(r.get(k),(int,float))]) for k in keys}
    return {"trials":trials,"seed":seed,"runs":rows,"aggregate":agg}

def sensitivity_sweep(run_fn: Callable[[dict[str,Any]], dict[str,Any]], grid: list[dict[str,Any]]) -> dict[str, Any]:
    rows=[]
    for params in grid:
        out=run_fn(params)
        rows.append({"params":params,"metrics":out})
    return {"cases":len(rows),"rows":rows}

def calibration_bins(pred_probs: list[float], outcomes: list[int], bins: int = 10) -> dict[str, Any]:
    pairs=[(min(1.0,max(0.0,float(p))),int(y)) for p,y in zip(pred_probs,outcomes)]
    out=[]
    ece=0.0; n=len(pairs) or 1
    for b in range(bins):
        lo=b/bins; hi=(b+1)/bins
        bucket=[(p,y) for p,y in pairs if (p>=lo and (p<hi or (b==bins-1 and p<=hi)))]
        if not bucket: continue
        conf=sum(p for p,_ in bucket)/len(bucket)
        acc=sum(y for _,y in bucket)/len(bucket)
        ece += abs(acc-conf)*len(bucket)/n
        out.append({"bin":b,"lo":lo,"hi":hi,"count":len(bucket),"avg_confidence":round(conf,6),"accuracy":round(acc,6)})
    return {"n":len(pairs),"bins":out,"ece":round(ece,6)}
