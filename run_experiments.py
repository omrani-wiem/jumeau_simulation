"""Lance les expériences en ligne de commande et exporte les CSV dans outputs/."""
import pathlib

import pandas as pd

from twin import analysis as an
from twin.config import build_scenarios

pd.options.display.float_format = "{:,.2f}".format
OUT = pathlib.Path("outputs"); OUT.mkdir(exist_ok=True)

scenarios = list(build_scenarios())
reps = an.compare(scenarios, n_rep=20)
summ = an.summarize(reps)
summ.to_csv(OUT / "kpis_scenarios.csv")

cols = ["cycle_mean_h", "cycle_p95_h", "etp_humain", "cost_total", "cost_per_invoice",
        "residual_error_rate", "rework_rate"]
print("\n=== Comparaison des scénarios (moyenne sur 20 réplications) ===")
print(summ[cols])

for sc in scenarios:
    print(f"\n--- Goulet : {sc.name} ---")
    print(an.bottleneck_table(sc, summ.loc[sc.name]).round(2).to_string(index=False))

sens = pd.concat([
    an.sensitivity(scenarios, "volume", [0.6, 0.8, 1.0, 1.2, 1.4]),
    an.sensitivity(scenarios, "error", [0.5, 1.0, 1.5, 2.0, 3.0]),
])
sens.to_csv(OUT / "sensibilite.csv", index=False)

reco = an.recommendations(scenarios, summ)
reco.to_csv(OUT / "recommandations.csv", index=False)
print("\n=== Recommandations ===")
print(reco.round(2).to_string(index=False))
