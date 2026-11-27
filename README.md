# 🧾 Mini jumeau numérique – traitement de factures (SimPy)

Simulation à événements discrets d'un processus de factures en 5 activités
(réception → saisie → contrôle → validation → paiement) pour comparer **3 scénarios** :

| # | Scénario | Idée |
|---|----------|------|
| 1 | Humain | état de départ, 100 % manuel |
| 2 | Workflow / RPA | saisie automatisée, 12 % d'exceptions reprises à la main |
| 3 | Hybride Humain + IA | RPA + agent IA en pré-contrôle, **validation humaine conservée** |

> ⚠️ **Données 100 % synthétiques** (arrivées de Poisson, durées lognormales, paramètres inventés
> mais plausibles). Les conclusions illustrent la méthode, pas un cas réel.

## Lancer

```bash
pip install -r requirements.txt
python run_experiments.py        # tableaux dans le terminal + CSV dans outputs/
streamlit run app.py             # tableau de bord
pytest -q                        # tests
# ou
docker build -t jumeau-factures . && docker run -p 8501:8501 jumeau-factures
```

## Structure

```
twin/config.py     paramètres (rôles, activités, scénarios, mise à l'échelle)
twin/engine.py     moteur SimPy : files d'attente, ressources par rôle, reprises, erreurs
twin/analysis.py   KPI, réplications + IC 95 %, goulet, sensibilité, recommandations
app.py             dashboard Streamlit (5 onglets)
tests/             reproductibilité, conservation du temps, bornes, cohérence métier
```

## Modèle en bref

- **Ressources limitées par rôle** (`simpy.Resource`) → les files d'attente émergent.
- **Erreur** introduite à la saisie ; le contrôle la détecte avec une probabilité `detect_prob`
  → retour en saisie (max 2 reprises) ; sinon **erreur résiduelle** (pénalité 45 €).
- **Coût** = temps actif × taux horaire + coûts variables (RPA/LLM) + licences imputées + pénalités.
- **ETP** = heures actives / heures ouvrées de la période.
- **Réplications** (20 par défaut) avec graines distinctes ; moyenne ± IC 95 %.
- Le système est **drainé** en fin de période (aucune facture tronquée).

## Résultats de référence (12 factures/h, 20 jours, 20 réplications)

| Scénario | Cycle moyen | Cycle P95 | ETP humains | Coût / facture | Erreurs résiduelles |
|---|---|---|---|---|---|
| Humain | 0,71 h | 1,46 h | 3,96 | 10,49 € | 0,9 % |
| Workflow RPA | 0,47 h | 0,99 h | 2,54 | 7,96 € | 0,2 % |
| Hybride Humain+IA | 0,25 h | 0,43 h | 2,05 | 7,31 € | 0,1 % |

- **Goulet (départ)** : le **contrôle** (utilisation ≈ 88 %, ≈ 62 % de l'attente totale).
- **Le RPA seul ne le résout pas** : le contrôle reste le goulet (87 % de l'attente). Il faut l'assister.
- **Dans le modèle hybride**, la validation humaine devient la première file, mais sans tension (≈ 2 min).
- **Sensibilité volumétrie** : à +20 % de volume, le scénario humain s'effondre (cycle 0,7 h → ~6 h,
  contrôle saturé) alors que l'hybride reste à ≈ 0,3 h.
- **Sensibilité erreur** : ×3 sur l'erreur de saisie → 3,7 % d'erreurs résiduelles en humain vs 0,2 % en hybride.

## Recommandations par activité (règles explicites dans `analysis.recommendations`)

Réception : **Conserver** · Saisie : **Automatiser (RPA)** · Contrôle : **Assister par agent IA** ·
Validation : **Conserver** (humain par conception ; à simplifier si elle devient chargée) · Paiement : **Conserver**.

## Limites assumées

Paramètres inventés ; journée continue (pas de pauses ni d'absences) ; pas de saisonnalité (fin de mois) ;
l'agent IA est modélisé par ses *effets* (durée, détection, coût) et non simulé ; coût à l'usage
(pas de coût de capacité inutilisée). Pistes : calibrer sur un journal d'événements réel (process mining),
ajouter des pics d'arrivée, optimiser les effectifs par scénario.

## Formulation pour le CV

> **Jumeau numérique d'un processus de traitement de factures** (projet personnel, données synthétiques) –
> Python, SimPy, Pandas, Streamlit, Docker, Git. Simulation à événements discrets (files d'attente,
> ressources par rôle, taux d'erreur, coûts) de 3 scénarios (humain, RPA, hybride humain + agent IA) ;
> identification du goulet d'étranglement, analyse de sensibilité (volumétrie, erreur) et recommandations
> par activité (conserver / simplifier / automatiser) restituées dans un tableau de bord interactif.
