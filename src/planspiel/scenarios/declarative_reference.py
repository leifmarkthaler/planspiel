"""
A declarative reference model (planspiel.model) - the static binary treatment
of causal_reference, written as a model and compiled: a mathematical test of
the compiler, not a study of anything real.

    X ~ Bernoulli(p_high)                         the risk group, observed at arrival
    treat                                         the agent's decision on seeing X
    U ~ Uniform(0, 1)                             the outcome disturbance
    Y = 1[U < risk(treat, X)] after 30 minutes     risk: 0.20/0.40 untreated, 0.10/0.20 treated

Known answer: risk difference treat_all - treat_none = -0.15 (risk 0.30 vs
0.15 with p_high = 0.5). Every draw is keyed [subject, mechanism,
opportunity] with its family, its static site and its effective time, so the outcome disturbance U is
the same under every policy - the individual counterfactual is exact.
"""
from ..model import Model, compile_into, fire, set_

M = Model("declarative_reference", version="0.1.0", horizon_min=24 * 60, subjects=10,
          arrival="(index - 1) * 60",
          params={"p_high": 0.5, "risk_low": 0.20, "risk_high": 0.40, "treated_factor": 0.5,
                  "outcome_after_min": 30},
          doc="the static binary treatment of causal_reference, declaratively")
M.baseline("high_risk", "bernoulli(p_high)", observed=True, doc="the risk group X")
M.state("treated", init="False", doc="treated (set by the decision)")
M.state("adverse", init="False",
        update="uniform(0, 1) < (risk_high if high_risk else risk_low) * (treated_factor if treated else 1)",
        on=["outcome"], doc="Y = 1[U < risk(treat, X)] - U keyed per subject and minute")
M.event("outcome", terminal=True, doc="the outcome is determined (fired by the decision's effect)")
M.action("decide", role="patient", fields={"treat": {"type": "bool", "doc": "treat this patient"}},
         on=["start"], effects=[set_("treated", "treat"), fire("outcome", delay=30)])
M.outcome("high_risk", "high_risk", kind="truth")
M.outcome("adverse", "adverse", kind="flag", better="lower", safety=True)
M.outcome("treated", "treated", kind="flag")


def _treat_all(obs):
    return {"treat": True}


def _treat_none(obs):
    return {"treat": False}


def _treat_high(obs):
    return {"treat": bool(obs["known"].get("high_risk"))}


compile_into(globals(), M, policies={"patient": {"treat_none": _treat_none, "treat_all": _treat_all,
                                                 "treat_high": _treat_high}})
