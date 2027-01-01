from __future__ import annotations
import argparse, json
from app.abm.mesa_simulation import run_simulation

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--agents', type=int, default=30)
    ap.add_argument('--steps', type=int, default=50)
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--trials', type=int, default=1)
    args=ap.parse_args()
    rows=[run_simulation(args.agents,args.steps,args.seed+i) for i in range(args.trials)]
    out=rows[0] if len(rows)==1 else {"trials":rows,"mean_output":sum(r['total_output'] for r in rows)/len(rows)}
    print(json.dumps(out, indent=2))

if __name__=='__main__': main()
