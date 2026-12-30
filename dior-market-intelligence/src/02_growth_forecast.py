"""
02_growth_forecast.py

Reproduit la mission "hypotheses de croissance, projections de marches" du
poste Business Analyst BD Dior :
  1. Harmonisation mensuel -> trimestriel
  2. Croissance QoQ, YoY et rolling 12 mois par region
  3. Projection a 2 trimestres par region (comparaison avec un naïf saisonnier et lissage exponentiel a tendance
     amortie -- PAS un Holt-Winters complet : 8 points trimestriels ne
     suffisent pas a estimer une saisonnalite propre, celle-ci etant deja
     injectee au niveau mensuel dans 01_build_proxy_data.py)
  4. VALIDATION ROLLING-ORIGIN (backtest) du forecast : MAPE / RMSE mesures
     sur plusieurs decoupages train/test, pas juste un fit "en confiance"
  5. CHINE traitee en 3 scenarios explicites (bearish/base/bullish) plutot
     qu'un pourcentage impose -- outil de decision, pas une affirmation

NOTE HONNETE SUR LES LIMITES : avec seulement 8-10 points trimestriels par
region, aucune methode de forecast n'est robuste au sens statistique strict.
Le backtest ci-dessous sert a QUANTIFIER cette fragilite (MAPE affiche), pas a
la nier. En production, il faudrait au moins 12-16 trimestres d'historique
avant de se fier a un forecast automatique pour une decision budgetaire.
"""

import json
import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

df = pd.read_csv(f"{DATA_DIR}/monthly_proxy_sellout.csv")
df["date"] = pd.to_datetime(df["mois"])
df["quarter"] = df["date"].dt.to_period("Q").astype(str)

# --- Agregation trimestrielle ---
# ATTENTION : stock_meur est un NIVEAU (photo de fin de mois), pas un flux --
# on ne le somme jamais sur le trimestre. Il faut d'abord agreger TOUS les
# couples region x ligne au niveau mensuel (stock total du portefeuille a la
# fin de ce mois), puis prendre le stock de FIN de trimestre (dernier mois),
# comme un vrai bilan de stock.
q_total_flows = df.groupby("quarter")[["sellout_meur", "sellin_meur"]].sum().reset_index()
monthly_stock_total = df.groupby(["mois", "quarter"])["stock_meur"].sum().reset_index()
q_total_stock = (
    monthly_stock_total.sort_values("mois").groupby("quarter")["stock_meur"].last().reset_index()
)
q_total = q_total_flows.merge(q_total_stock, on="quarter")
q_region = df.groupby(["quarter", "region"])["sellout_meur"].sum().reset_index()

# --- Croissance QoQ, YoY, rolling 12 mois ---
q_total["growth_qoq_pct"] = q_total["sellout_meur"].pct_change() * 100
q_total["growth_yoy_pct"] = q_total["sellout_meur"].pct_change(4) * 100
q_total["rolling_12m_meur"] = q_total["sellout_meur"].rolling(4).sum()

# --- Couverture de stock (semaines) au niveau agrege, pour lecture retail ---
q_total["couverture_semaines_moy"] = (q_total["stock_meur"] / (q_total["sellout_meur"] / 13)).round(1)  # 1 trimestre = 13 semaines

# ----------------------------------------------------------------------------
# BACKTEST ROLLING-ORIGIN : on ne se contente pas d'un seul fit sur tout
# l'historique. On simule ce qu'un analyste aurait vu a 2 moments differents,
# et on mesure l'erreur reelle du forecast sur les trimestres suivants.
# ----------------------------------------------------------------------------
def seasonal_naive(train, horizon=2):
    """Repeat the same quarter from the previous year."""
    if len(train)<4:
        raise ValueError("Four quarterly observations required")
    return np.resize(np.asarray(train[-4:],dtype=float),horizon)

def holt(train,horizon=2):
    return ExponentialSmoothing(train,trend="add",damped_trend=True).fit().forecast(horizon)

def backtest_region(values,min_train=4,horizon=2):
    """Compare both methods on identical, complete future horizons without leakage."""
    errors={"seasonal_naive":[],"holt_damped":[]}
    for origin in range(min_train,len(values)-horizon+1):
        train,test=values[:origin],np.asarray(values[origin:origin+horizon])
        preds={"seasonal_naive":seasonal_naive(train,horizon),"holt_damped":holt(train,horizon)}
        # MAPE is defined here because every generated sell-out is strictly positive.
        if (test<=0).any(): raise ValueError("MAPE requires strictly positive actuals")
        for method,pred in preds.items():
            errors[method].append({"origin_quarter_index":origin,
             "mape_pct":float(np.mean(np.abs((test-pred)/test))*100),
             "rmse_meur":float(np.sqrt(np.mean((test-pred)**2)))})
    out={}
    for method,splits in errors.items():
        out[method]={"splits":splits,"avg_mape_pct":float(np.mean([x["mape_pct"] for x in splits])),
                     "avg_rmse_meur":float(np.mean([x["rmse_meur"] for x in splits]))}
    return out

backtests={}
forecasts={}
for region in df["region"].unique():
    series=q_region[q_region["region"]==region].sort_values("quarter")
    values=series["sellout_meur"].to_numpy()
    scores=backtest_region(values)
    selected=min(scores,key=lambda m:scores[m]["avg_mape_pct"])
    backtests[region]={"selected_method":selected,"methods":scores,**scores[selected]}
    fcast=(seasonal_naive if selected=="seasonal_naive" else holt)(values,2)
    future=pd.period_range(pd.Period(series["quarter"].iloc[-1],freq="Q")+1,periods=2,freq="Q")
    forecasts[region]={"history_quarters":series["quarter"].tolist(),"history_values":values.round(1).tolist(),
        "forecast_quarters":[str(x) for x in future],"forecast_values":np.asarray(fcast).round(1).tolist(),
        "selected_method":selected,"backtest_avg_mape_pct":round(scores[selected]["avg_mape_pct"],2)}

# ----------------------------------------------------------------------------
# CHINE : 3 scenarios explicites plutot qu'un pourcentage arbitraire.
# On rejoue la construction du sell-out Chine sous les 3 hypotheses (bearish/base/bullish) pour montrer la sensibilite du forecast au choix  d'hypothese -- c'est l'outil de decision demande, pas une prediction unique.
# Les amplitudes doivent rester identiques a celles de 01_build_proxy_data.py.
# ----------------------------------------------------------------------------
CHINA_SCENARIOS = {"bearish": 0.00, "base": 0.05, "bullish": 0.12}

def china_factor(month, amplitude):
    t = (month.year - 2024) * 12 + month.month
    t0 = (2025 - 2024) * 12 + 9
    if t < t0:
        return 0.97
    progress = min((t - t0) / 9, 1.0)
    return 0.97 + progress * amplitude

china_rows = df[df["region"] == "Chine"].copy()
china_scenarios_quarterly = {}
for scenario, amplitude in CHINA_SCENARIOS.items():
    # on neutralise le facteur "base" deja applique a l'historique, puis on
    # reapplique le facteur du scenario teste, pour comparer a iso-reste
    base_factor = china_rows["date"].apply(lambda m: china_factor(m, CHINA_SCENARIOS["base"]))
    scenario_factor = china_rows["date"].apply(lambda m: china_factor(m, amplitude))
    adjusted = china_rows["sellout_meur"] * (scenario_factor / base_factor)
    tmp = china_rows.copy()
    tmp["sellout_scenario"] = adjusted
    tmp["quarter"] = tmp["date"].dt.to_period("Q").astype(str)
    q_scenario = tmp.groupby("quarter")["sellout_scenario"].sum()
    china_scenarios_quarterly[scenario] = {
        "quarters": q_scenario.index.tolist(),
        "values": [round(v, 1) for v in q_scenario.values],
    }

# --- Series mensuelles par region (chart principal) ---
monthly_region = (
    df.groupby(["mois", "region"])["sellout_meur"].sum().reset_index()
    .pivot(index="mois", columns="region", values="sellout_meur")
    .reset_index()
)

# --- Stock / couverture mensuelle globale (pour le chart sell-in/stock) ---
monthly_stock = df.groupby("mois")[["sellout_meur", "sellin_meur", "stock_meur"]].sum().reset_index()

# --- Mix par ligne produit (12 derniers mois) ---
last_12 = df[df["date"] >= df["date"].max() - pd.DateOffset(months=11)]
mix_line = last_12.groupby("ligne_produit")["sellout_meur"].sum()
mix_line_pct = (mix_line / mix_line.sum() * 100).round(1).to_dict()

# --- KPIs ---
china_q = q_region[q_region["region"] == "Chine"].sort_values("quarter")
china_growth_yoy_pct = round(
    (china_q["sellout_meur"].iloc[-1] / china_q["sellout_meur"].iloc[-5] - 1) * 100, 1
) if len(china_q) >= 5 else None
global_growth_yoy_pct = round(q_total["growth_yoy_pct"].dropna().iloc[-1], 1) if q_total["growth_yoy_pct"].notna().any() else None

kpis = {
    "sellout_total_2025_meur": round(df[df["mois"].str.startswith("2025")]["sellout_meur"].sum(), 1),
    "sellout_total_2026h1_meur": round(df[(df["date"] >= "2026-01-01") & (df["date"] < "2026-07-01")]["sellout_meur"].sum(), 1),
    "china_growth_yoy_pct": china_growth_yoy_pct,
    "china_growth_yoy_period": str(china_q["quarter"].iloc[-1]),
    "global_growth_yoy_pct": global_growth_yoy_pct,
    "mix_ligne_produit_pct": mix_line_pct,
    "couverture_semaines_actuelle": float(q_total["couverture_semaines_moy"].iloc[-1]),
}

output = {
    "monthly_region": monthly_region.to_dict(orient="records"),
    "monthly_stock": monthly_stock.to_dict(orient="records"),
    "quarterly_total": q_total.astype(object).where(pd.notna(q_total),None).to_dict(orient="records"),
    "forecasts_by_region": forecasts,
    "backtests_by_region": backtests,
    "china_scenarios_quarterly": china_scenarios_quarterly,
    "kpis": kpis,
}

with open(f"{DATA_DIR}/dashboard_data.json", "w") as f:
    json.dump(output, f, indent=2, default=str, allow_nan=False)

print("KPIs:", json.dumps(kpis, indent=2))
print("\nBacktest MAPE moyen par region:")
for r, b in backtests.items():
    print(f"  {r}: {b['selected_method']} MAPE={b['avg_mape_pct']:.2f}%  RMSE={b['avg_rmse_meur']:.2f}M€  ({len(b['splits'])} splits)")
print("\nChine - forecast 2 prochains trimestres:", forecasts["Chine"]["forecast_values"],
      "  model ", forecasts["Chine"]["selected_method"])
print("Chine - scenarios (derniers trimestres):")
for s, v in china_scenarios_quarterly.items():
    print(f"  {s}: {v['values'][-3:]}")
