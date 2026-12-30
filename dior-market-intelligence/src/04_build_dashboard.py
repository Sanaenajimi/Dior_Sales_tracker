"""Combine the reproducible analysis outputs and regenerate both dashboard copies."""
import json
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
def main():
    data=ROOT/"data"
    f=json.loads((data/"dashboard_data.json").read_text())
    survival=json.loads((data/"survival_curve.json").read_text())
    f.update({k:v for k,v in survival.items() if k!="curve"})
    f["survival_curve"]=survival["curve"]
    f["china_future_sensitivity"]={"bearish":0.97/1.02,"base":1.0,"bullish":1.09/1.02}
    public=pd.read_csv(data/"quarterly_public_figures.csv")
    f["quarterly_public_figures"]=public.to_dict("records")
    labels={"organic_growth":"croissance organique","adjusted_lfl_growth":"comparables ajustées",
            "dollar_sales_growth":"ventes USD (sell-out)"}
    selection=public[public.metric.isin(labels) & public.entity.isin([
        "LVMH Parfums & Cosmetiques","L'Oreal Luxe","L'Oreal Group","Circana US Prestige Beauty"])]
    f["competitor_benchmark"]=[{"period":r.period,"entity":r.entity,"growth":r.value,
       "metric_label":labels[r.metric],"scope":r.scope,"source_url":r.source_url}
       for r in selection.itertuples()]
    text=json.dumps(f,ensure_ascii=False,allow_nan=False,indent=2)
    (data/"dashboard_full.json").write_text(text+"\n",encoding="utf-8")
    template=(ROOT/"dashboard/template.html").read_text(encoding="utf-8")
    assert template.count("__DATA_JSON__")==1
    html=template.replace("__DATA_JSON__",json.dumps(f,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("</","<\\/"))
    (ROOT/"dashboard/index.html").write_text(html,encoding="utf-8")
    (ROOT.parent/"docs/index.html").write_text(html,encoding="utf-8")
    print("Both dashboard copies generated")
if __name__=="__main__":main()
