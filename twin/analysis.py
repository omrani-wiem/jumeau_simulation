"""Indicateurs, réplications, goulet d'étranglement, sensibilité, recommandations."""
from __future__ import annotations

from typing import Dict, Iterable, List

import numpy as np
import pandas as pd

from .config import ACTIVITY_ORDER, Scenario, scale_scenario
from .engine import SimResult, run_once


def compute_kpis(sc: Scenario, res: SimResult) -> Dict[str, float]:
    df = res.invoices
    horizon_h = sc.days * sc.hours_per_day
    k: Dict[str, float] = {
        "n_invoices": len(df),
        "cycle_mean_h": df.cycle_min.mean() / 60,
        "cycle_p95_h": df.cycle_min.quantile(0.95) / 60,
        "rework_rate": (df.rework > 0).mean(),
        "residual_error_rate": df.residual_error.mean(),
    }
    for a in sc.activities:
        k[f"wait_{a.name}"] = df[f"wait_{a.name}"].mean()
    for r in sc.roles:
        busy = res.busy_min.get(r.name, 0.0)
        k[f"etp_{r.name}"] = busy / 60 / horizon_h          # ETP = heures actives / heures ouvrées
        k[f"util_{r.name}"] = busy / (r.capacity * res.makespan_min)
    k["etp_humain"] = sum(k[f"etp_{r.name}"] for r in sc.roles if r.is_human)

    # Coûts par activité : main d'œuvre + variable + licences imputées à l'activité utilisatrice
    months = sc.days / 20.0
    fixed = {r.name: r.monthly_fixed_cost * months for r in sc.roles}
    used_roles = {a.role for a in sc.activities}
    orphan_fixed = sum(v for n, v in fixed.items() if n not in used_roles)  # ex. agent IA
    for a in sc.activities:
        c = res.act_labour.get(a.name, 0.0) + res.act_unit.get(a.name, 0.0) + fixed.get(a.role, 0.0)
        if a.name == "controle":
            c += orphan_fixed          # l'agent IA assiste le contrôle
        k[f"cost_{a.name}"] = c
    k["cost_errors"] = df.residual_error.sum() * sc.error_penalty
    k["cost_total"] = sum(k[f"cost_{a.name}"] for a in sc.activities) + k["cost_errors"]
    k["cost_per_invoice"] = k["cost_total"] / len(df)
    return k


def replicate(sc: Scenario, n_rep: int = 20, seed0: int = 1000) -> pd.DataFrame:
    rows = []
    for i in range(n_rep):
        row = compute_kpis(sc, run_once(sc, seed=seed0 + i))
        row.update(scenario=sc.name, rep=i)
        rows.append(row)
    return pd.DataFrame(rows)


def summarize(reps: pd.DataFrame) -> pd.DataFrame:
    """Moyenne par scénario + demi-largeur de l'IC à 95 % (suffixe _ci95)."""
    g = reps.drop(columns=["rep"]).groupby("scenario")
    mean = g.mean(numeric_only=True)
    n = reps.groupby("scenario").size()
    half = g.std(numeric_only=True).div(np.sqrt(n), axis=0) * 1.96
    return mean.join(half.add_suffix("_ci95"))


def compare(scenarios: Iterable[Scenario], n_rep: int = 20) -> pd.DataFrame:
    return pd.concat([replicate(s, n_rep) for s in scenarios], ignore_index=True)


def bottleneck_table(sc: Scenario, mean_kpis: pd.Series) -> pd.DataFrame:
    total_wait = sum(mean_kpis[f"wait_{a.name}"] for a in sc.activities) or 1.0
    rows = [{
        "activite": a.name, "role": a.role,
        "taux_utilisation": mean_kpis[f"util_{a.role}"],
        "attente_moy_min": mean_kpis[f"wait_{a.name}"],
        "part_attente": mean_kpis[f"wait_{a.name}"] / total_wait,
    } for a in sc.activities]
    t = pd.DataFrame(rows).sort_values("attente_moy_min", ascending=False).reset_index(drop=True)
    t["goulet"] = t.index == 0
    return t


def sensitivity(scenarios: List[Scenario], param: str, values: List[float],
                n_rep: int = 8) -> pd.DataFrame:
    """Fait varier `param` ('volume' ou 'error', facteurs multiplicatifs), un seul à la fois."""
    out = []
    for v in values:
        for sc in scenarios:
            reps = replicate(scale_scenario(sc, **{param: v}), n_rep)
            m = reps.drop(columns=["rep", "scenario"]).mean()
            m["scenario"], m["facteur"], m["parametre"] = sc.name, v, param
            out.append(m)
    return pd.DataFrame(out)


def recommendations(scenarios: List[Scenario], summary: pd.DataFrame,
                    protected=("validation",), saving_threshold=0.30, wait_cut_threshold=0.50,
                    load_threshold=0.80, wait_share_threshold=0.30,
                    min_wait_min=5.0) -> pd.DataFrame:
    """Règles explicites : Automatiser / Assister par IA, Simplifier, Conserver.

    1. Un levier (défini dans `Scenario.levers`) est retenu pour une activité si, dans un scénario
       qui la modifie, le coût d'activité baisse d'au moins `saving_threshold` OU l'attente
       baisse d'au moins `wait_cut_threshold` (levier qui débloque un goulet).
    2. Sinon « Simplifier » si l'activité est chargée (utilisation >= seuil, ou forte part de
       l'attente ET attente absolue >= `min_wait_min`), sinon « Conserver ».
    3. Les activités « protégées » (humaines par conception, ex. validation) ne sont jamais
       automatisées : elles sont évaluées dans le modèle cible (hybride).
    """
    base, hybrid = scenarios[0], scenarios[-1]
    b, h = summary.loc[base.name], summary.loc[hybrid.name]
    wait_b = {a: b[f"wait_{a}"] for a in ACTIVITY_ORDER}
    wait_h = {a: h[f"wait_{a}"] for a in ACTIVITY_ORDER}

    def loaded(util, wait, share):
        return util >= load_threshold or (share >= wait_share_threshold and wait >= min_wait_min)

    rows = []
    for a in base.activities:
        n = a.name
        best_saving, best_cut, lever = 0.0, 0.0, ""
        for sc in scenarios[1:]:
            label = dict(sc.levers).get(n)
            if not label:
                continue
            row = summary.loc[sc.name]
            sv = (b[f"cost_{n}"] - row[f"cost_{n}"]) / b[f"cost_{n}"] if b[f"cost_{n}"] else 0.0
            cut = (wait_b[n] - row[f"wait_{n}"]) / wait_b[n] if wait_b[n] > 1e-9 else 0.0
            if sv + cut > best_saving + best_cut:
                best_saving, best_cut, lever = sv, cut, label
        share_b = wait_b[n] / (sum(wait_b.values()) or 1)
        share_h = wait_h[n] / (sum(wait_h.values()) or 1)
        if n in protected:
            if loaded(h[f"util_{a.role}"], wait_h[n], share_h):
                action, why = "Simplifier", "Reste le point dur du modèle cible : revoir seuils d'approbation, délégations, lots."
            else:
                action, why = "Conserver", "Humain conservé (contrôle interne) ; charge et attente acceptables dans le modèle cible."
        elif lever and (best_saving >= saving_threshold or best_cut >= wait_cut_threshold):
            action = lever
            why = f"Coût d'activité {-best_saving:+.0%}, attente {-best_cut:+.0%} vs scénario de départ."
        elif loaded(b[f"util_{a.role}"], wait_b[n], share_b):
            action, why = "Simplifier", "Activité chargée sans levier d'automatisation rentable."
        else:
            action, why = "Conserver", "Faible charge et faible attente : peu de valeur à gagner."
        rows.append({"activite": n, "action": action, "justification": why,
                     "gain_cout": best_saving, "reduction_attente": best_cut,
                     "utilisation_depart": b[f"util_{a.role}"],
                     "part_attente_depart": share_b})
    return pd.DataFrame(rows)
