# Beauty retail · Forecasting demand and tracking product launches

**Independent Dior Beauty case study · Python · pandas · statsmodels · lifelines**

When launch sales slow down, should a retail team revise its forecast or investigate a particular product segment? I built two analyses that explore this question at different time scales.

[Dashboard source](dior-market-intelligence/dashboard/index.html) · [Detailed methodology in French](dior-market-intelligence/README.md)

## Two decisions, two methods

| Decision | Method | Interpretation |
| --- | --- | --- |
| Plan the next quarter | [Exponential smoothing and rolling backtests](dior-market-intelligence/src/02_growth_forecast.py) | Compare forecast errors using MAPE and RMSE across historical cutoffs. |
| Review launch momentum | [Kaplan–Meier curves](dior-market-intelligence/src/03_lifecycle_survival.py) | Estimate the share of launches that have yet to cross a slowdown threshold over time. |

## Data boundaries

Public company and market figures provide context. Monthly sales, inventories and product launch trajectories are **simulated**. The results illustrate a decision process and do not represent actual Dior performance. With only 8–10 quarters per region, rankings between forecasting methods are sensitive to the test window.

## Reproduce the analysis

```bash
cd dior-market-intelligence
python -m pip install -r requirements.txt
python src/01_build_proxy_data.py
python src/02_growth_forecast.py
python src/03_lifecycle_survival.py
python -m http.server 8000
```

Open [the dashboard](http://localhost:8000/dashboard/) locally. Read the [data generation code](dior-market-intelligence/src/01_build_proxy_data.py) before interpreting the scenarios.
