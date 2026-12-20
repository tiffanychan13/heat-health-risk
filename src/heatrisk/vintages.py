"""Real-time versions ("vintages") of the daily heat ED series.

The NYC Health Department publishes the daily heat-syndrome ED counts by
pushing updated ``edheatYYYY_live.csv`` files to the public GitHub repository
nychealth/EHDP-data. Every push is a dated git commit, so the repository's
history records exactly which counts were public at any moment.

This module

* rebuilds a table of every published version from a local clone of that
  repository (``python -m heatrisk.vintages /path/to/EHDP-data``), and
* answers "what could the city see at 8 a.m. on day t?" (``asof``).

The resulting table is saved to data/raw/ehdp/heat-syndrome-vintages/ so the
analysis does not need the clone.
"""

import argparse
import io
import subprocess
from pathlib import Path

import pandas as pd

from heatrisk.data import NY_TZ, RAW_DIR, load_csv

VINTAGE_DIR = RAW_DIR / "ehdp/heat-syndrome-vintages"
VINTAGE_FILE = VINTAGE_DIR / "ed_vintages.csv"
# The folder was renamed several times; older versions live under earlier names.
SRC_DIRS = ["datafeatures/heatsyndrome", "data-features/heatsyndrome",
            "key-topics/heatsyndrome", "key-topics/heat-syndrome"]


def _git(repo, *args) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout


def build_vintages(ehdp_repo, years=range(2021, 2027)) -> pd.DataFrame:
    """Every published version of each live file, one row per (version, date).

    ``pub`` is the commit time in New York local time: the moment that version
    became public.
    """
    rows = []
    for year in years:
        paths = [f"{d}/edheat{year}_live.csv" for d in SRC_DIRS]
        log = _git(ehdp_repo, "log", "--all", "--format=%H %cI", "--name-only", "--", *paths)
        entries, cur = [], None
        for line in log.split("\n"):
            if not line.strip():
                continue
            if " " in line:
                cur = line.split()
            else:
                entries.append((cur[0], cur[1], line))
        for commit, ts, path in dict.fromkeys(entries):
            try:
                text = _git(ehdp_repo, "show", f"{commit}:{path}")
            except subprocess.CalledProcessError:   # file deleted in this commit
                continue
            if not text.strip():
                continue
            df = pd.read_csv(io.StringIO(text))
            df.columns = [c.strip('"') for c in df.columns]
            df = df.rename(columns={"END_DATE": "date", "HEAT_ED_VISIT_COUNT": "N",
                                    "MAX_DAILY_TEMP": "H"})
            df["pub"] = ts
            df["file_year"] = year
            df["commit"] = commit[:10]
            rows.append(df[["pub", "file_year", "commit", "date", "N", "H"]])
    v = pd.concat(rows, ignore_index=True)
    v["pub"] = pd.to_datetime(v["pub"], utc=True).dt.tz_convert(NY_TZ)
    v["date"] = pd.to_datetime(v["date"])
    v = v.drop_duplicates(["pub", "file_year", "date"])
    return v.sort_values(["pub", "date"]).reset_index(drop=True)


def load_vintages(path: Path = VINTAGE_FILE) -> pd.DataFrame:
    v = load_csv(path)
    v["pub"] = pd.to_datetime(v["pub"], utc=True).dt.tz_convert(NY_TZ)
    v["date"] = pd.to_datetime(v["date"])
    return v


def asof(vintages: pd.DataFrame, decision_days, hour: int = 8) -> pd.DataFrame:
    """Latest published version at ``hour`` a.m. (New York) on each decision day.

    Returns one row per decision day t with
        pub          publication time of the version in use (NaT if none yet)
        last_date    last date that version covers
        stale        t - last_date, in days (2 = yesterday is not yet published)
    """
    days = pd.DatetimeIndex(decision_days)
    cutoff = (days + pd.Timedelta(hours=hour)).tz_localize(NY_TZ)
    pubs = (vintages.groupby("pub")["date"].max().rename("last_date")
            .reset_index().sort_values("pub"))
    q = pd.DataFrame({"t": days, "cutoff": cutoff}).sort_values("cutoff")
    out = pd.merge_asof(q, pubs, left_on="cutoff", right_on="pub",
                        direction="backward", allow_exact_matches=False)
    out["stale"] = (out["t"] - out["last_date"]).dt.days
    return out.set_index("t").loc[days, ["pub", "last_date", "stale"]]


def asof_counts(vintages: pd.DataFrame, decision_days, lags=(2, 3, 4), hour: int = 8) -> pd.DataFrame:
    """ED counts as the city saw them at ``hour`` a.m. on each decision day.

    Column ``N_rt_lag{k}`` is the count for day t-k in the version available at
    the cutoff. If that day was not yet published, the most recent published
    count is carried forward (what an analyst reading the portal would use),
    and ``stale`` records how old it was.
    """
    a = asof(vintages, decision_days, hour)
    by_pub = {p: g.set_index("date")["N"] for p, g in vintages.groupby("pub")}
    out = pd.DataFrame(index=a.index)
    out["stale"] = a["stale"]
    for k in lags:
        vals = []
        for t, p in zip(a.index, a["pub"]):
            if pd.isna(p):
                vals.append(float("nan"))
                continue
            s = by_pub[p]
            d = t - pd.Timedelta(days=k)
            s = s[s.index <= d]
            vals.append(float(s.iloc[-1]) if len(s) and (d - s.index[-1]).days < 30 else float("nan"))
        out[f"N_rt_lag{k}"] = vals
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Rebuild ED vintages from a clone of nychealth/EHDP-data.")
    ap.add_argument("ehdp_repo", help="path to a local clone (a blob-less clone is enough)")
    args = ap.parse_args()
    v = build_vintages(args.ehdp_repo)
    VINTAGE_DIR.mkdir(parents=True, exist_ok=True)
    v.to_csv(VINTAGE_FILE, index=False)
    print(f"{v['pub'].nunique()} versions, {len(v)} rows -> {VINTAGE_FILE}")


if __name__ == "__main__":
    main()
