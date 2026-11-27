"""Moteur de simulation à événements discrets (SimPy).

Flux d'une facture :
  réception -> saisie -> contrôle -> [si erreur détectée : retour saisie (max N fois)]
            -> validation -> paiement
Une erreur non détectée au contrôle devient une « erreur résiduelle » (pénalité de coût).
Le temps simulé ne compte que les heures ouvrées (journée continue de `hours_per_day`).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Dict

import numpy as np
import pandas as pd
import simpy

from .config import Activity, Scenario


@dataclass
class SimResult:
    invoices: pd.DataFrame
    busy_min: Dict[str, float]       # minutes actives par rôle
    act_labour: Dict[str, float]     # € main d'œuvre par activité
    act_unit: Dict[str, float]       # € coûts variables (IA/RPA) par activité
    makespan_min: float


def _lognormal(rng: np.random.Generator, mean: float, cv: float) -> float:
    sigma2 = np.log(1 + cv ** 2)
    mu = np.log(mean) - sigma2 / 2
    return float(rng.lognormal(mu, np.sqrt(sigma2)))


def run_once(sc: Scenario, seed: int = 0) -> SimResult:
    rng = np.random.default_rng(seed)
    env = simpy.Environment()
    roles = {r.name: r for r in sc.roles}
    resources = {r.name: simpy.PriorityResource(env, capacity=r.capacity) for r in sc.roles}
    busy = defaultdict(float)
    labour = defaultdict(float)
    unit = defaultdict(float)
    acts = {a.name: a for a in sc.activities}
    records = []

    horizon = sc.days * sc.hours_per_day * 60.0
    mean_gap = 60.0 / sc.arrival_rate_per_h

    def step(act: Activity, rec: dict):
        """Exécute une activité ; retourne True si une erreur est introduite."""
        use = act
        if act.fallback is not None and rng.random() < act.fallback_rate:
            use = act.fallback
        t_ask = env.now
        with resources[use.role].request(priority=0) as req:
            yield req
            wait = env.now - t_ask
            dur = _lognormal(rng, use.mean_min, use.cv)
            yield env.timeout(dur)
        busy[use.role] += dur
        labour[act.name] += dur / 60.0 * roles[use.role].hourly_cost
        unit[act.name] += use.unit_cost
        rec[f"wait_{act.name}"] += wait
        rec[f"service_{act.name}"] += dur
        return rng.random() < use.error_rate

    def invoice(i: int):
        rec = defaultdict(float)
        rec["id"], rec["arrival"] = i, env.now
        yield from step(acts["reception"], rec)
        rework, err = 0, False
        while True:
            err = yield from step(acts["saisie"], rec)
            yield from step(acts["controle"], rec)
            if err and rework < sc.max_rework and rng.random() < acts["controle"].detect_prob:
                rework += 1
                continue
            break
        yield from step(acts["validation"], rec)
        yield from step(acts["paiement"], rec)
        rec["finish"] = env.now
        rec["rework"] = rework
        rec["residual_error"] = bool(err)
        records.append(dict(rec))

    day_min = sc.hours_per_day * 60.0
    peaked = sc.peak_days > 0 and sc.peak_factor != 1.0
    max_factor = max(1.0, sc.peak_factor)

    def rate_factor(t: float) -> float:
        day_in_month = int(t // day_min) % 20
        return sc.peak_factor if day_in_month >= 20 - sc.peak_days else 1.0

    def arrivals():
        i = 0
        while True:
            # Sans pic : Poisson homogène. Avec pic : amincissement (thinning) d'un Poisson de cadence max.
            yield env.timeout(rng.exponential(mean_gap / (max_factor if peaked else 1.0)))
            if env.now >= horizon:
                return
            if peaked and rng.random() >= rate_factor(env.now) / max_factor:
                continue
            env.process(invoice(i))
            i += 1

    def breaks(role):
        """Pause quotidienne : une personne par poste, prioritaire sur la file mais sans interrompre une tâche."""
        for day in range(sc.days):
            yield env.timeout(max(0.0, day * day_min + sc.break_start_h * 60.0 - env.now))
            for _ in range(role.capacity):
                env.process(take_break(role.name))

    def take_break(name):
        with resources[name].request(priority=-1) as req:
            yield req
            yield env.timeout(sc.break_min)

    env.process(arrivals())
    if sc.break_min > 0:
        for r in sc.roles:
            if r.is_human:
                env.process(breaks(r))
    env.run()  # s'arrête quand toutes les factures sont traitées (pas de troncature)

    df = pd.DataFrame(records)
    df["cycle_min"] = df["finish"] - df["arrival"]
    return SimResult(df, dict(busy), dict(labour), dict(unit), float(env.now))
