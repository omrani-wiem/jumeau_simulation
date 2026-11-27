import pandas as pd
import pytest

from twin import analysis as an
from twin.config import build_scenarios, scale_scenario
from twin.engine import run_once


def test_reproducible_with_seed():
    sc = build_scenarios(days=3)[0]
    a, b = run_once(sc, 7).invoices, run_once(sc, 7).invoices
    pd.testing.assert_frame_equal(a, b)


def test_no_invoice_lost_and_times_consistent():
    sc = build_scenarios(days=3)[0]
    df = run_once(sc, 1).invoices
    assert len(df) > 0 and df.id.is_unique
    assert (df.cycle_min >= 0).all()
    # cycle = attentes + temps de service (le temps n'est jamais « perdu »)
    total = df[[c for c in df if c.startswith(("wait_", "service_"))]].sum(axis=1)
    assert total.sub(df.cycle_min).abs().max() < 1e-6


def test_utilisation_is_bounded():
    for sc in build_scenarios(days=3):
        k = an.compute_kpis(sc, run_once(sc, 2))
        assert all(0 <= v <= 1.0001 for key, v in k.items() if key.startswith("util_"))


def test_more_volume_means_longer_cycle():
    sc = build_scenarios(days=5)[0]
    low = an.replicate(scale_scenario(sc, volume=0.6), 4).cycle_mean_h.mean()
    high = an.replicate(scale_scenario(sc, volume=1.2), 4).cycle_mean_h.mean()
    assert high > low


def test_baseline_bottleneck_is_controle():
    sc = build_scenarios(days=10)[0]
    summ = an.summarize(an.replicate(sc, 5))
    assert an.bottleneck_table(sc, summ.loc[sc.name]).iloc[0].activite == "controle"


def test_hybrid_not_slower_than_baseline():
    scs = build_scenarios(days=10)
    s = an.summarize(an.compare(scs, 5))
    assert s.loc[scs[2].name, "cycle_mean_h"] < s.loc[scs[0].name, "cycle_mean_h"]
