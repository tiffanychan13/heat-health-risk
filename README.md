# Risk-Based Heat-Response Activation in New York City

Tiffany Chan · ESE 5971 Practicum in Data Analytics and Statistics · Fall 2026

**Final report:** [`notebooks/04_final_report.ipynb`](notebooks/04_final_report.ipynb) (saved with outputs) · **Graded version:** tag `final-report`

## Project objective

Each warm-season morning, NYC Emergency Management decides whether to activate the citywide heat-response package (cooling centers, outreach, messaging) for the next day. The current trigger is a fixed forecast heat index: 100°F on any day, or 95°F on two consecutive days.

This project estimates, from information public at 8 a.m., the probability $p_t$ that tomorrow will be a *high-burden day* (at least 14 heat-related ED visits citywide). It activates when $p_t \ge 1/(1+c)$, where $c$ is how many false alarms the city would trade for one missed high-burden day. The project then asks how much of any improvement over the current rule comes from **better information** and how much from **activating more often**.

**Main finding.** A forecast-only model (forecasts for today, tomorrow and the day after, plus day of season) catches 42 of 48 high-burden days in held-out 2023–25 seasons, at about 25 activation days per season. NYC's rule catches 30 at about 12 per season. **At NYC's own activation count, the model catches 32 vs. 30** (95% block-bootstrap interval for the difference: −2 to +3). Prediction quality is high, but its incremental decision value at equal resources is small. ED counts are published around noon for the previous day, so at 8 a.m. they lag at least two days, and they add no predictive value.

## Repository organization

```
heat-health-risk/
  README.md                 this file
  requirements.txt          minimum package versions
  requirements-lock.txt     exact versions used for the final report
  pyproject.toml            installs src/heatrisk as a package
  notebooks/
    04_final_report.ipynb      FINAL ANALYTICAL REPORT (run this)
    01_data_exploration_and_cleaning.ipynb   EDA record (Milestone 3)
    milestone2_analysis.ipynb                Milestone 2 record (superseded)
  src/heatrisk/
    data.py          loaders for ED, forecast and alert files
    features.py      decision-day tables; build_eligible_table + check_eligibility (8 a.m. release rules)
    vintages.py      rebuilds every published version of the ED files from the DOHMH git history
    models.py        L2 logistic regression and negative-binomial count model
    validation.py    expanding-window evaluation with nested forward-chaining selection; feature sets
    policies.py      decision loss, threshold 1/(1+c), NYC and comparison rules, budgeted policies
    evaluate.py      per-season tables, calibration, budget curves, block bootstrap, episodes
    plots.py         figure style
    download.py      re-downloads the pinned NYC Health files
    decision.py      superseded Milestone 2 helper (kept so old notebooks run)
  tests/
    test_data_features.py   loaders and Milestone 3 table (13 tests)
    test_decision.py        superseded helper
    test_final.py           expected-loss example, timestamp eligibility, fold isolation, policies (12 tests)
  data/
    raw/ehdp/heat-syndrome/            ED counts (EHDP files)
    raw/ehdp/heat-syndrome-vintages/   ed_vintages.csv: 566 published versions with timestamps
    raw/iem/mos/                       NWS MEX forecasts, LaGuardia, 2021-2026
    raw/iem/alerts/                    NWS watches, warnings, advisories, zone NYZ072
    external/                          HVI and cooling-site reference files (not used in the final model)
  reports/figures/          final_fig1..5 are produced by the final notebook
  docs/data_log.md          provenance of every file
  docs/assumptions.md       assumptions and open questions
```

## Environment setup

Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt    # or requirements-lock.txt for the exact versions
pip install -e .
```

## Execution order

1. `pytest` (25 tests, a few seconds).
2. Open `notebooks/04_final_report.ipynb`, choose Restart Kernel, then Run All (about 30 seconds). Alternatively:
   `jupyter nbconvert --to notebook --execute notebooks/04_final_report.ipynb --inplace`
3. The notebook writes `reports/figures/final_fig1..5`. Nothing needs to be run before it: it reads the raw files and builds every table in memory.

The only random step is the block bootstrap (seed 5971). There are no credentials, external services or GPU requirements.

## Data acquisition and processing

All data are public, aggregated and committed to the repository. No individual-level records are used.

| Data | Source | How obtained |
|---|---|---|
| Daily heat-syndrome ED visits and observed max heat at LaGuardia, May-Sep 2017-2026 | NYC DOHMH, [nychealth/EHDP-data](https://github.com/nychealth/EHDP-data) | `python -m heatrisk.download` (pinned to commit `08d6e68`) |
| Every published version of the 2021-2026 live ED files, with publication time | Git history of the same repository | `git clone --filter=blob:none https://github.com/nychealth/EHDP-data` then `python -m heatrisk.vintages <clone>` (built from commit `19d060f`, 16 Dec 2026) |
| NWS GFS-MEX MOS forecasts, KLGA, 00 and 12 UTC runs, 2021-2026 | [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/mos/fe.phtml) | Web form; settings in `docs/data_log.md` |
| NWS heat advisories and warnings, zone NYZ072 | [IEM VTEC search](https://mesonet.agron.iastate.edu/vtec/search.php) | Web form; settings in `docs/data_log.md` |

**Processing:** `heatrisk.features.build_eligible_table` makes one row per 8 a.m. decision. It uses the 00 UTC forecast run (the 12 UTC run is nominally issued at the decision time) and ED history ending at least two days before the decision. `check_eligibility` enforces these release rules.

## Known limitations

- Six seasons, three outer test seasons and 48 test high-burden days. Season-level uncertainty is large.
- 2026 had been examined in earlier milestones, so it is reported as retrospective evidence, not an untouched test.
- The loss scores retrospective prioritization, not cases prevented. Historical ED counts already reflect past activations.
- The cause of the 2025-26 rise in ED counts (mostly on cool days) is unexplained.
- The exact release time of MEX bulletins is not archived. The 00 UTC run is used because its 8 p.m. run time leaves 12 hours before the decision.
- 2026 ED counts are provisional at the source.
