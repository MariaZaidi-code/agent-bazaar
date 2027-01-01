"""Mesa ABM simulation demo for course alignment (Lec 1/2/3/12).

Models local agent interactions that produce emergent global consensus/resource patterns.
This is an educational ABM companion to AgentBazaar's operational MAS.
"""
from __future__ import annotations
from dataclasses import dataclass
import random
try:
    import mesa
except Exception:  # optional dependency
    mesa = None

class SimpleAgent(mesa.Agent if mesa else object):
    def __init__(self, model, opinion: float, resources: float):
        if mesa:
            super().__init__(model)
        self.model=model; self.opinion=opinion; self.resources=resources
    def step(self):
        # interact with a few neighbors and adjust opinion/resources (local rules)
        others=[a for a in self.model.agents if a is not self]
        if not others: return
        k=min(3,len(others))
        neighbors=self.model.random.sample(others,k)
        avg=sum(n.opinion for n in neighbors)/k
        # social influence + small noise
        self.opinion = max(0.0, min(1.0, self.opinion*0.8 + avg*0.2 + self.model.random.uniform(-0.02,0.02)))
        # resource exchange (emergent inequality/coordination measurable)
        partner=self.model.random.choice(neighbors)
        if self.resources > partner.resources:
            delta=min(1.0,(self.resources-partner.resources)*0.05)
            self.resources -= delta; partner.resources += delta
        # task contribution
        self.model.total_output += 0.1 + (1-abs(self.opinion-avg))*0.1

class AgentBazaarABM(mesa.Model if mesa else object):
    def __init__(self, n=30, seed=42):
        if mesa:
            super().__init__(seed=seed)
        else:
            self.random=random.Random(seed); self.agents=[]
        self.total_output=0.0
        for _ in range(n):
            a=SimpleAgent(self, opinion=self.random.random(), resources=self.random.uniform(5,15))
            if not mesa: self.agents.append(a)
            else: # mesa auto-registers
                pass
    def step(self):
        self.total_output=0.0
        if mesa:
            self.agents.shuffle_do("step")
        else:
            self.random.shuffle(self.agents)
            for a in list(self.agents): a.step()

def run_simulation(agents:int=30, steps:int=50, seed:int=42)->dict:
    if mesa is None:
        # fallback simple local simulation without Mesa installed
        random.seed(seed)
        opinions=[random.random() for _ in range(agents)]
        resources=[random.uniform(5,15) for _ in range(agents)]
        total=0.0
        for _ in range(steps):
            total=0.0
            for i in range(agents):
                js=random.sample([j for j in range(agents) if j!=i], k=min(3,agents-1))
                avg=sum(opinions[j] for j in js)/len(js)
                opinions[i]=max(0,min(1,opinions[i]*0.8+avg*0.2+random.uniform(-0.02,0.02)))
                p=random.choice(js)
                if resources[i]>resources[p]:
                    d=min(1.0,(resources[i]-resources[p])*0.05); resources[i]-=d; resources[p]+=d
                total += 0.1 + (1-abs(opinions[i]-avg))*0.1
        mean_op=sum(opinions)/len(opinions)
        var=sum((o-mean_op)**2 for o in opinions)/len(opinions)
        return {"engine":"fallback","agents":agents,"steps":steps,"seed":seed,"mean_opinion":mean_op,"opinion_variance":var,"gini_resources":_gini(resources),"total_output":total,
                "emergence_note":"Consensus/inequality emerge from local neighbor influence and resource exchange rules."}
    model=AgentBazaarABM(n=agents, seed=seed)
    for _ in range(steps): model.step()
    opinions=[a.opinion for a in model.agents]
    resources=[a.resources for a in model.agents]
    mean_op=sum(opinions)/len(opinions)
    var=sum((o-mean_op)**2 for o in opinions)/len(opinions)
    return {"engine":"mesa","agents":agents,"steps":steps,"seed":seed,"mean_opinion":mean_op,"opinion_variance":var,"gini_resources":_gini(resources),"total_output":model.total_output,
            "emergence_note":"Consensus/inequality emerge from local neighbor influence and resource exchange rules."}

def _gini(xs:list[float])->float:
    xs=sorted(max(0.0,x) for x in xs); n=len(xs); s=sum(xs)
    if n==0 or s==0: return 0.0
    return 1 - (2*sum((i+1)*x for i,x in enumerate(xs))/(n*s)) + 1/n
