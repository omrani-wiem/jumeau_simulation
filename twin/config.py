"""Paramètres du modèle et définition des 3 scénarios.

Toutes les valeurs sont des HYPOTHÈSES SYNTHÉTIQUES (aucune donnée réelle).
Unités : durées en minutes, coûts en euros, cadence en factures/heure ouvrée.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional, Tuple


@dataclass(frozen=True)
class Role:
    name: str
    capacity: int                 # nb de personnes (ou de robots) en parallèle
    hourly_cost: float = 0.0      # coût chargé €/h (humains)
    monthly_fixed_cost: float = 0.0  # licence / run (robots, agent IA)
    is_human: bool = True


@dataclass(frozen=True)
class Activity:
    name: str
    role: str
    mean_min: float               # durée moyenne de traitement
    cv: float = 0.4               # coefficient de variation (loi lognormale)
    error_rate: float = 0.0       # proba d'introduire une erreur
    detect_prob: float = 0.0      # (contrôle) proba de détecter une erreur existante
    unit_cost: float = 0.0        # coût variable par facture (ex. appel LLM)
    fallback: Optional["Activity"] = None   # variante humaine en cas d'exception
    fallback_rate: float = 0.0    # part des factures qui basculent sur le fallback


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    roles: Tuple[Role, ...]
    activities: Tuple[Activity, ...]
    levers: Tuple[Tuple[str, str], ...] = ()  # (activité, libellé du levier) modifiés par ce scénario
    arrival_rate_per_h: float = 12.0
    days: int = 20
    hours_per_day: float = 8.0
    error_penalty: float = 45.0   # coût d'une erreur résiduelle (litige, doublon, retard)
    max_rework: int = 2
    # --- réalisme optionnel (désactivé par défaut : les résultats de référence ne changent pas)
    break_min: float = 0.0        # pause déjeuner des rôles humains (min/jour), prise sans interrompre une tâche
    break_start_h: float = 4.0    # heure de la pause, en heures après le début de journée
    peak_days: int = 0            # nb de derniers jours ouvrés du mois (cycle de 20 j) en pic d'arrivées
    peak_factor: float = 1.0      # multiplicateur de cadence pendant le pic


ACTIVITY_ORDER = ["reception", "saisie", "controle", "validation", "paiement"]
LABELS = {
    "reception": "1 Réception",
    "saisie": "2 Saisie",
    "controle": "3 Contrôle",
    "validation": "4 Validation",
    "paiement": "5 Paiement",
}


def build_scenarios(arrival_rate: float = 12.0, human_error: float = 0.06,
                    days: int = 20) -> Tuple[Scenario, Scenario, Scenario]:
    common = dict(arrival_rate_per_h=arrival_rate, days=days)

    accueil = Role("accueil", 1, 22)
    saisie_r = Role("saisie", 2, 24)
    controle_r = Role("controle", 1, 32)
    manager = Role("manager", 1, 48)
    compta = Role("compta", 1, 34)

    reception = Activity("reception", "accueil", 2.0, 0.3)
    saisie_h = Activity("saisie", "saisie", 7.5, 0.4, error_rate=human_error)
    controle_h = Activity("controle", "controle", 4.2, 0.4, detect_prob=0.85)
    validation = Activity("validation", "manager", 3.0, 0.5)
    paiement = Activity("paiement", "compta", 2.5, 0.3)

    # 1) 100 % humain
    humain = Scenario(
        name="1 Humain",
        description="Toutes les activités sont réalisées par des humains.",
        roles=(accueil, saisie_r, controle_r, manager, compta),
        activities=(reception, saisie_h, controle_h, validation, paiement),
        **common,
    )

    # 2) Workflow / RPA : saisie automatisée, 12 % d'exceptions repassent à l'humain
    robot = Role("robot_rpa", 2, 0.0, monthly_fixed_cost=1200, is_human=False)
    saisie_rpa = Activity(
        "saisie", "robot_rpa", 0.8, 0.2, error_rate=0.01, unit_cost=0.05,
        fallback=saisie_h, fallback_rate=0.12,
    )
    rpa = Scenario(
        name="2 Workflow RPA",
        description="Saisie automatisée par RPA ; 12 % d'exceptions traitées à la main.",
        roles=(accueil, Role("saisie", 1, 24), controle_r, manager, compta, robot),
        activities=(reception, saisie_rpa, controle_h, validation, paiement),
        levers=(("saisie", "Automatiser (RPA)"),),
        **common,
    )

    # 3) Hybride : RPA + agent IA en assistance du contrôle, validation humaine conservée
    agent = Role("agent_ia", 3, 0.0, monthly_fixed_cost=800, is_human=False)
    controle_ia = Activity(
        "controle", "controle", 1.8, 0.4, detect_prob=0.95, unit_cost=0.30,
    )
    hybride = Scenario(
        name="3 Hybride Humain+IA",
        description="RPA en saisie + pré-contrôle par agent IA (l'humain valide), validation 100 % humaine.",
        roles=(accueil, Role("saisie", 1, 24), controle_r, manager, compta, robot, agent),
        activities=(reception, saisie_rpa, controle_ia, validation, paiement),
        levers=(("saisie", "Automatiser (RPA)"), ("controle", "Assister par agent IA")),
        **common,
    )
    return humain, rpa, hybride


def _scale_activity(a: Activity, error: float) -> Activity:
    fb = _scale_activity(a.fallback, error) if a.fallback else None
    return replace(a, error_rate=min(1.0, a.error_rate * error), fallback=fb)


def scale_scenario(sc: Scenario, volume: float = 1.0, error: float = 1.0) -> Scenario:
    """Multiplie la volumétrie et/ou le taux d'erreur (analyse de sensibilité)."""
    return replace(
        sc,
        arrival_rate_per_h=sc.arrival_rate_per_h * volume,
        activities=tuple(_scale_activity(a, error) for a in sc.activities),
    )
