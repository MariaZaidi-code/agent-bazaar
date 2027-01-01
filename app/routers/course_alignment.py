from __future__ import annotations

from fastapi import Request

from app.abm.mesa_simulation import run_simulation
from app.evaluation.experiments import calibration_bins, repeated_trials, sensitivity_sweep


def register_course_routes(application, services, session_context, new_id):
    @application.get('/api/course/abm-simulation')
    async def abm_simulation(request: Request, agents: int = 30, steps: int = 50, seed: int = 42, trials: int = 1):
        rows=[run_simulation(agents=agents, steps=steps, seed=seed+i) for i in range(max(1,min(trials,20)))]
        if len(rows)==1: return rows[0]
        import statistics
        return {'trials': len(rows), 'seed': seed, 'runs': rows,
                'aggregate': {k: {'mean': statistics.fmean([r[k] for r in rows]), 'min': min(r[k] for r in rows), 'max': max(r[k] for r in rows)}
                              for k in ['mean_opinion','opinion_variance','gini_resources','total_output']}}

    @application.post('/api/course/evaluation/repeated-trials')
    async def evaluation_repeated_trials(payload: dict, request: Request):
        # lightweight synthetic trial over internal deterministic planner/ranking behavior for reproducibility
        trials=int(payload.get('trials',5))
        seed=int(payload.get('seed',42))
        state=services(request)
        def run_one(_seed:int):
            # deterministic proxy metrics from available services/config
            tools=len(getattr(state,'catalogue',[])) if hasattr(state,'catalogue') else 0
            return {'success_proxy':1.0, 'latency_ms': 5.0, 'cost_usd_est': 0.0, 'tools_visible': float(tools)}
        return repeated_trials(run_one, trials=max(1,min(trials,50)), seed=seed)

    @application.post('/api/course/evaluation/sensitivity')
    async def evaluation_sensitivity(payload: dict, request: Request):
        grid=payload.get('grid') or [{'alpha':a,'beta':b} for a in [0.2,0.5,0.8] for b in [0.2,0.5,0.8]]
        def run_case(params):
            a=float(params.get('alpha',0.5))
            b=float(params.get('beta',0.5))
            score=round((a*0.7 + b*0.3),6)
            return {'score':score,'decision':'accept' if score>=0.5 else 'review'}
        return sensitivity_sweep(run_case, grid)

    @application.post('/api/course/evaluation/calibration')
    async def evaluation_calibration(payload: dict, request: Request):
        probs=[float(x) for x in (payload.get('predicted_probabilities') or [0.1,0.4,0.7,0.9])]
        outcomes=[int(x) for x in (payload.get('outcomes') or [0,0,1,1])]
        return calibration_bins(probs, outcomes, bins=int(payload.get('bins',10)))
