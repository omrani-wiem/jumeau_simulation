"""Tableau de bord Streamlit : comparaison de 3 scénarios d'un processus de traitement de factures.
DONNÉES SYNTHÉTIQUES — hypothèses modifiables dans la barre latérale."""
from dataclasses import replace

import pandas as pd
import streamlit as st

from twin import analysis as an
from twin.config import ACTIVITY_ORDER, LABELS, build_scenarios

st.set_page_config(page_title="Jumeau numérique – factures", page_icon="🧾", layout="wide")
st.title("🧾 Jumeau numérique – traitement des factures")
st.caption("Simulation à événements discrets (SimPy) · données synthétiques, non issues d'un cas réel")

# ---------------------------------------------------------------- paramètres
with st.sidebar:
    st.header("Hypothèses")
    arrival = st.slider("Volumétrie (factures / heure)", 6.0, 20.0, 12.0, 0.5)
    err = st.slider("Taux d'erreur de saisie humaine", 0.0, 0.20, 0.06, 0.01, format="%.2f")
    days = st.slider("Durée simulée (jours ouvrés)", 5, 40, 20)
    n_rep = st.slider("Réplications", 5, 40, 20, help="Plus il y en a, plus les intervalles de confiance sont serrés.")
    st.subheader("Réalisme (optionnel)")
    break_min = st.slider("Pause déjeuner humaine (min/jour)", 0, 90, 0, 15)
    peak_days = st.slider("Pic de fin de mois : nb de jours", 0, 5, 0)
    peak_factor = st.slider("Pic de fin de mois : × cadence", 1.0, 3.0, 1.0, 0.25)
    st.caption("Chaque réplication = une simulation avec un autre tirage aléatoire.")


def realistic(scs, break_min, peak_days, peak_factor):
    return [replace(s, break_min=break_min, peak_days=peak_days, peak_factor=peak_factor) for s in scs]


@st.cache_data(show_spinner="Simulation en cours…")
def run_all(arrival, err, days, n_rep, break_min, peak_days, peak_factor):
    scs = realistic(build_scenarios(arrival, err, days), break_min, peak_days, peak_factor)
    summ = an.summarize(an.compare(scs, n_rep))
    return scs, summ, an.recommendations(scs, summ)


@st.cache_data(show_spinner="Analyse de sensibilité (≈ 20-40 s)…")
def run_sens(arrival, err, days, break_min, peak_days, peak_factor):
    scs = realistic(build_scenarios(arrival, err, days), break_min, peak_days, peak_factor)
    vol = an.sensitivity(scs, "volume", [0.6, 0.8, 1.0, 1.2, 1.4], n_rep=6)
    erreur = an.sensitivity(scs, "error", [0.5, 1.0, 1.5, 2.0, 3.0], n_rep=6)
    return vol, erreur


scs, summ, reco = run_all(arrival, err, days, n_rep, break_min, peak_days, peak_factor)
base, hybrid = scs[0].name, scs[-1].name

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["📊 Comparaison", "🚧 Goulet d'étranglement", "📈 Sensibilité", "✅ Recommandations", "ℹ️ Hypothèses"])

# ---------------------------------------------------------------- comparaison
with tab1:
    c = st.columns(4)
    d = lambda col: summ.loc[hybrid, col] / summ.loc[base, col] - 1
    c[0].metric("Temps de cycle moyen (h)", f"{summ.loc[hybrid,'cycle_mean_h']:.2f}", f"{d('cycle_mean_h'):+.0%} vs humain", delta_color="inverse")
    c[1].metric("Coût / facture (€)", f"{summ.loc[hybrid,'cost_per_invoice']:.2f}", f"{d('cost_per_invoice'):+.0%} vs humain", delta_color="inverse")
    c[2].metric("ETP humains", f"{summ.loc[hybrid,'etp_humain']:.2f}", f"{d('etp_humain'):+.0%} vs humain", delta_color="inverse")
    c[3].metric("Erreurs résiduelles", f"{summ.loc[hybrid,'residual_error_rate']:.2%}",
                f"{summ.loc[hybrid,'residual_error_rate'] - summ.loc[base,'residual_error_rate']:+.2%} pt", delta_color="inverse")
    st.caption("Indicateurs du scénario hybride Humain+IA, comparés au scénario 100 % humain.")

    table = summ[["cycle_mean_h", "cycle_p95_h", "etp_humain", "cost_total", "cost_per_invoice",
                  "rework_rate", "residual_error_rate"]].rename(columns={
        "cycle_mean_h": "Cycle moyen (h)", "cycle_p95_h": "Cycle P95 (h)", "etp_humain": "ETP humains",
        "cost_total": "Coût total (€)", "cost_per_invoice": "Coût / facture (€)",
        "rework_rate": "Taux de reprise", "residual_error_rate": "Erreur résiduelle"})
    st.dataframe(table.style.format({"Cycle moyen (h)": "{:.2f}", "Cycle P95 (h)": "{:.2f}", "ETP humains": "{:.2f}",
                                     "Coût total (€)": "{:,.0f}", "Coût / facture (€)": "{:.2f}",
                                     "Taux de reprise": "{:.1%}", "Erreur résiduelle": "{:.2%}"}),
                 width="stretch")
    l, r = st.columns(2)
    l.subheader("Temps de cycle moyen (h)"); l.bar_chart(summ["cycle_mean_h"])
    r.subheader("Coût total (€)")
    cost = pd.DataFrame({
        "Activités (main d'œuvre + outils)": summ["cost_total"] - summ["cost_errors"],
        "Erreurs résiduelles": summ["cost_errors"]})
    r.bar_chart(cost)
    st.subheader("Charge par rôle (ETP)")
    roles = sorted({r.name for s in scs for r in s.roles})
    etp = pd.DataFrame({s.name: {r: summ.loc[s.name].get(f"etp_{r}", 0.0) for r in roles} for s in scs})
    st.bar_chart(etp)

# ---------------------------------------------------------------- goulet
with tab2:
    pick = st.selectbox("Scénario", [s.name for s in scs], index=0)
    sc = next(s for s in scs if s.name == pick)
    bt = an.bottleneck_table(sc, summ.loc[pick])
    top = bt.iloc[0]
    st.info(f"**Goulet d'étranglement : {top.activite}** (utilisation {top.taux_utilisation:.0%}, "
            f"attente moyenne {top.attente_moy_min:.1f} min, {top.part_attente:.0%} de l'attente totale).")
    l, r = st.columns(2)
    wait = pd.DataFrame({s.name: {LABELS[a]: summ.loc[s.name][f"wait_{a}"] for a in ACTIVITY_ORDER} for s in scs})
    l.subheader("Attente moyenne par activité (min)"); l.bar_chart(wait)
    util = pd.DataFrame({LABELS[a.name]: {"Utilisation": summ.loc[pick][f"util_{a.role}"]} for a in sc.activities}).T
    r.subheader(f"Taux d'utilisation – {pick}"); r.bar_chart(util)
    st.dataframe(bt.style.format({"taux_utilisation": "{:.0%}", "attente_moy_min": "{:.1f}", "part_attente": "{:.0%}"}),
                 width="stretch", hide_index=True)

# ---------------------------------------------------------------- sensibilité
with tab3:
    st.write("Chaque paramètre varie **seul** (facteur multiplicatif sur le scénario courant). "
             "Le calcul est plus long : il se lance à la demande.")
    if st.button("Lancer l'analyse de sensibilité"):
        st.session_state["sens"] = run_sens(arrival, err, days, break_min, peak_days, peak_factor)
    if "sens" in st.session_state:
        vol, erreur = st.session_state["sens"]
        metric = st.selectbox("Indicateur", {
            "cycle_mean_h": "Temps de cycle moyen (h)", "cost_per_invoice": "Coût / facture (€)",
            "residual_error_rate": "Taux d'erreur résiduelle", "etp_humain": "ETP humains"}.keys(),
            format_func=lambda k: {"cycle_mean_h": "Temps de cycle moyen (h)", "cost_per_invoice": "Coût / facture (€)",
                                   "residual_error_rate": "Taux d'erreur résiduelle", "etp_humain": "ETP humains"}[k])
        l, r = st.columns(2)
        l.subheader("Effet de la volumétrie (× volume)")
        l.line_chart(vol.pivot(index="facteur", columns="scenario", values=metric))
        r.subheader("Effet du taux d'erreur (× taux)")
        r.line_chart(erreur.pivot(index="facteur", columns="scenario", values=metric))

# ---------------------------------------------------------------- recommandations
with tab4:
    st.write("Règles : levier retenu si **gain de coût ≥ 30 %** ou **attente réduite ≥ 50 %** ; "
             "validation protégée (humaine) ; sinon *Simplifier* si l'activité est chargée, sinon *Conserver*.")
    out = reco.copy()
    out["activite"] = out["activite"].map(LABELS)
    st.dataframe(out.style.format({"gain_cout": "{:.0%}", "reduction_attente": "{:.0%}",
                                   "utilisation_depart": "{:.0%}", "part_attente_depart": "{:.0%}"}),
                 width="stretch", hide_index=True)

# ---------------------------------------------------------------- hypothèses
with tab5:
    for s in scs:
        with st.expander(f"{s.name} — {s.description}"):
            st.dataframe(pd.DataFrame([{"rôle": r.name, "capacité": r.capacity, "€/h": r.hourly_cost,
                                        "licence €/mois": r.monthly_fixed_cost, "humain": r.is_human} for r in s.roles]),
                         hide_index=True)
            st.dataframe(pd.DataFrame([{"activité": a.name, "rôle": a.role, "durée moy. (min)": a.mean_min, "CV": a.cv,
                                        "taux d'erreur": a.error_rate, "détection": a.detect_prob,
                                        "coût unitaire €": a.unit_cost, "part d'exceptions": a.fallback_rate}
                                       for a in s.activities]), hide_index=True)
    st.markdown("""
**Limites assumées** : données et paramètres synthétiques ; arrivées de Poisson et durées lognormales ;
journée continue par défaut (pauses et pics de fin de mois en option dans la barre latérale ; pas d'absences) ; coût = temps actif × taux horaire (+ licences, coûts unitaires,
pénalité d'erreur) ; l'IA est modélisée par ses effets (durée, détection, coût) et non simulée.
""")
