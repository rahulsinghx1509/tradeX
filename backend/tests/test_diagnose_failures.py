"""DX-1.0 diagnosis script: cost split and slippage what-ifs (read-only, no data needed)."""

import importlib.util
import sys
from pathlib import Path

import pandas as pd

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load():
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("diagnose_failures", SCRIPTS / "diagnose_failures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_split_from_slippage_and_charges_columns():
    d = _load()
    df = pd.DataFrame({"gross_pnl": [300.0, -100.0], "slippage": [140.0, 140.0],
                       "charges": [60.0, 60.0], "net_pnl": [100.0, -300.0]})
    row = d.summarize(d.split_costs(df))
    assert row["gross"] == 200 and row["net"] == -200
    assert row["net@0x slip"] == 200 - 120          # charges only
    assert row["net@0.5x slip"] == 200 - 120 - 140  # half the slippage


def test_split_from_net_2x_column():
    d = _load()
    df = pd.DataFrame({"gross": [500.0], "net": [300.0], "net_2x": [150.0]})
    t = d.split_costs(df)
    assert t["slip"].iloc[0] == 150 and t["charges"].iloc[0] == 50


def test_missing_reports_folder_is_not_an_error(tmp_path):
    d = _load()
    d.REPORTS = tmp_path
    assert d.main([]) == 1  # nothing found, report still written
    assert (tmp_path / "diagnose_failures.md").exists()


def test_costs_not_separable_show_as_missing_not_zero():
    d = _load()
    df = pd.DataFrame({"gross": [500.0, -100.0], "costs": [200.0, 200.0], "pnl": [300.0, -300.0]})
    row = d.summarize(d.split_costs(df))
    assert pd.isna(row["slip"]) and pd.isna(row["charges"]) and d.fmt(row["slip"]) == "-"
    assert row["costs/trade"] == 200
