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
tests/             reproductibilité, conservation du temps, bornes, cohérence métier, pauses, pics
```

## Modèle en bref

- **Ressources limitées par rôle** (`simpy.Resource`) → les files d'attente émergent.
- **Erreur** introduite à la saisie ; le contrôle la détecte avec une probabilité `detect_prob`
  → retour en saisie (max 2 reprises) ; sinon **erreur résiduelle** (pénalité 45 €).
- **Coût** = temps actif × taux horaire + coûts variables (RPA/LLM) + licences imputées + pénalités.
- **ETP** = heures actives / heures ouvrées de la période.
- **Réplications** (20 par défaut) avec graines distinctes ; moyenne ± IC 95 %.
- Le système est **drainé** en fin de période (aucune facture tronquée).
- **Réalisme optionnel** (désactivé par défaut, réglable dans la barre latérale ou via `Scenario`) :
  `break_min` (pause déjeuner des rôles humains, prise sans interrompre une tâche) et
  `peak_days` / `peak_factor` (pic d'arrivées sur les derniers jours d'un mois de 20 jours ouvrés,
  par amincissement d'un Poisson). Les résultats de référence ci-dessous sont sans ces options.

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

- Paramètres inventés (données synthétiques).
- **L'agent IA est modélisé par ses effets** (durée, détection, coût) et **non simulé** : pas d'hallucinations,
  de dérive ni de variabilité propre au modèle.
- Pauses et pics de fin de mois : **disponibles en option mais non utilisés dans les résultats de référence**.
  Les pauses sont simplifiées (une par poste, toutes à la même heure, pas d'absences ni de congés).
- Coût à l'usage (pas de coût de capacité inutilisée) ; effectifs identiques d'un scénario à l'autre.
- Pistes : calibrer sur un journal d'événements réel (process mining), optimiser les effectifs par scénario.

## Points à connaître

- **Corrections en cours de route** : mes premières règles de recommandation donnaient des conclusions fausses
  (mauvais libellé de levier pour la saisie, validation classée « à simplifier » à tort). Règle actuelle :
  un levier est retenu si le coût baisse d'au moins 30 % **ou** si l'attente baisse d'au moins 50 %.
- **Pour l'entretien** : savoir expliquer **pourquoi le contrôle est le goulet** (utilisation ≈ 88 %, ≈ 62 % de
  l'attente) **et pourquoi le RPA seul ne le règle pas** (il n'agit que sur la saisie ; le contrôle reste saturé).
  Ce raisonnement compte plus que les chiffres, qui dépendent des hypothèses.
- **Robustesse** : avec pauses (60 min) et pic de fin de mois (3 jours à ×2), les leviers retenus restent les mêmes
  (RPA sur la saisie, agent IA sur le contrôle) ; la validation passe en « Simplifier ». Les cycles s'allongent
  fortement en humain (≈ 6,7 h) mais restent ≈ 1,5 h en hybride.
- **Non testé : le build Docker.** Le `Dockerfile` est standard, mais l'image n'a pas été construite (pas de démon Docker
  disponible dans mon environnement). Ce qui a été vérifié : tests (`pytest`, 9 passent) et démarrage de l'application
  avec réponse `ok` sur `/_stcore/health`. Lancez `docker build -t jumeau-factures .` de votre côté.

## Formulation pour le CV

> **Jumeau numérique d'un processus de traitement de factures** (projet personnel, données synthétiques) –
> Python, SimPy, Pandas, Streamlit, Docker, Git. Simulation à événements discrets (files d'attente,
> ressources par rôle, taux d'erreur, coûts) de 3 scénarios (humain, RPA, hybride humain + agent IA) ;
> identification du goulet d'étranglement, analyse de sensibilité (volumétrie, erreur) et recommandations
> par activité (conserver / simplifier / automatiser) restituées dans un tableau de bord interactif.
