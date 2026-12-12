"""入札のふしぎ指標：調達ポータルの落札実績オープンデータから、
連続落札・1社集中・随意契約の割合・年度末集中を府省・会社ごとに数値化する。"""
from collections import defaultdict

from lib import oc, pportal

YEARS = 11


def run():
    df = pportal.load(YEARS)
    fy_max = int(df["fy"].max())
    # 名称は最新のものを使う
    names = df.sort_values("date").groupby("key")["company"].last().to_dict()
    df["tnorm"] = df["title"].map(pportal.norm_title)

    # 1) 連続落札：同じ府省・同じ案件名（年度表記を除く）を同じ会社が何年度続けて落札したか
    g = df[df["tnorm"].str.len() >= 6].groupby(["ministry", "tnorm", "key"])
    streak = []
    for (m, t, k), x in g:
        fys = sorted(set(x["fy"]))
        if len(fys) < 3:
            continue
        best = cur = 1
        end = fys[0]
        for a, b in zip(fys, fys[1:]):
            cur = cur + 1 if b == a + 1 else 1
            if cur >= best:
                best, end = cur, b
        if best >= 3:
            streak.append({"title": x.sort_values("date")["title"].iloc[-1], "ministry": m, "company": names.get(k, k),
                           "years": best, "last": end, "amount": float(x["price"].sum()) / 1e8, "n": int(len(x)),
                           "zuii": float(x["zuii"].mean())})
    # 他社が1度も落札していない案件に限る（同じ案件名で別の会社の落札があれば除く）
    others = df.groupby(["ministry", "tnorm"])["key"].nunique()
    streak = [s for s in streak if others.get((s["ministry"], pportal.norm_title(s["title"])), 1) == 1]
    streak.sort(key=lambda s: (-s["years"], -s["amount"]))
    oc.check(len(streak) > 50, "連続落札の案件が少なすぎます(%d)" % len(streak))

    # 2) 府省ごとの指標（直近5年度）
    r5 = df[df["fy"] > fy_max - 5]
    mins = []
    for m, x in r5.groupby("ministry"):
        tot = x["price"].sum()
        if tot < 1e9 or len(x) < 100:
            continue
        byc = x.groupby("key")["price"].sum().sort_values(ascending=False)
        top3 = byc.iloc[:3].sum() / tot
        mar = x[x["date"].dt.month == 3]["price"].sum() / tot
        zu = x[x["zuii"]]["price"].sum() / tot
        tok = x[x["method_name"].str.contains("特定業者")]["price"].sum() / tot
        mins.append({"ministry": m, "total": tot / 1e8, "n": int(len(x)), "top1": byc.iloc[0] / tot, "top1_name": names.get(byc.index[0], byc.index[0]),
                     "top3": top3, "march": mar, "zuii": zu, "tokutei": tok})
    oc.check(len(mins) >= 15, "府省の数が少なすぎます")

    # 3) 会社ごと：受注総額と、1つの府省への依存度
    comp = []
    for k, x in r5.groupby("key"):
        tot = x["price"].sum()
        if tot < 5e8:
            continue
        bym = x.groupby("ministry")["price"].sum().sort_values(ascending=False)
        comp.append({"company": names.get(k, k), "total": tot / 1e8, "n": int(len(x)), "main": bym.index[0], "dep": bym.iloc[0] / tot,
                     "zuii": x[x["zuii"]]["price"].sum() / tot})
    comp.sort(key=lambda c: -c["total"])

    per = "%d〜%d年度" % (fy_max - 4, fy_max)
    src = [{"name": "落札実績オープンデータ", "org": "調達ポータル（デジタル庁）", "url": pportal.PAGE, "license": "政府標準利用規約（第2.0版）"}]
    meth = ("調達ポータルの落札実績オープンデータ（国の府省等）を使いました。連続落札は、府省と案件名（年度・回数などの表記を除く）が同じ案件を、"
            "同じ会社だけが3年度以上続けて落札しているもの（他社の落札が一度もないもの）です。府省・会社の指標は%sの合計です。" % per)
    meth_en = "Source: p-portal open award data. A streak = the same ministry and job title (year words removed) won only by the same company for 3+ consecutive fiscal years."
    R = [
        {"id": "streak", "tab": "毎年同じ会社", "tab_en": "Same winner", "title": "同じ仕事を、同じ会社が何年も続けて落札",
         "title_en": "Same job, same winner, year after year", "desc": "連続した年度数が多い順。ほかの会社が一度も落札していない案件だけです。",
         "rows": streak[:2000], "method": meth, "method_en": meth_en, "share_label": "company", "share_value": "years",
         "trend": oc.trend(streak, "ministry", 100, "件", "件"),
         "columns": [{"key": "title", "label": "案件名（最新）", "label_en": "Job (latest)"}, {"key": "company", "label": "落札した会社", "label_en": "Winner"},
                     {"key": "ministry", "label": "府省", "label_en": "Ministry"}, {"key": "years", "label": "連続年度", "label_en": "Years in a row", "type": "num", "bar": True},
                     {"key": "amount", "label": "落札額の合計（億円）", "label_en": "Total (100M JPY)", "type": "num", "fmt": "1"}, {"key": "zuii", "label": "随意契約の割合", "label_en": "Negotiated share", "type": "num", "fmt": "pct"}]},
        {"id": "top1", "tab": "1社集中", "tab_en": "Concentration", "title": "府省別 落札額の1社集中度", "title_en": "Top-1 company share by ministry",
         "desc": per + "。最大の1社が落札額の何割を占めるか。", "rows": sorted(mins, key=lambda m: -m["top1"]), "method": meth, "method_en": meth_en,
         "share_label": "ministry", "share_value": "top1",
         "columns": [{"key": "ministry", "label": "府省", "label_en": "Ministry"}, {"key": "top1", "label": "最大1社の割合", "label_en": "Top-1 share", "type": "num", "fmt": "pct", "bar": True},
                     {"key": "top1_name", "label": "最大の会社", "label_en": "Top company"}, {"key": "top3", "label": "上位3社の割合", "label_en": "Top-3 share", "type": "num", "fmt": "pct"},
                     {"key": "total", "label": "落札額（億円）", "label_en": "Total (100M JPY)", "type": "num", "fmt": "1"}]},
        {"id": "zuii", "tab": "随意契約", "tab_en": "Negotiated", "title": "府省別 随意契約（特定の業者）の割合", "title_en": "Sole-source share by ministry",
         "desc": per + "。落札額のうち、競争によらず特定の業者と結んだ契約の割合。", "rows": sorted(mins, key=lambda m: -m["tokutei"]), "method": meth, "method_en": meth_en,
         "share_label": "ministry", "share_value": "tokutei",
         "columns": [{"key": "ministry", "label": "府省", "label_en": "Ministry"}, {"key": "tokutei", "label": "特定業者との随意契約", "label_en": "Sole-source", "type": "num", "fmt": "pct", "bar": True},
                     {"key": "zuii", "label": "随意契約全体", "label_en": "All negotiated", "type": "num", "fmt": "pct"}, {"key": "total", "label": "落札額（億円）", "label_en": "Total (100M JPY)", "type": "num", "fmt": "1"}]},
        {"id": "march", "tab": "年度末", "tab_en": "Year-end", "title": "府省別 3月に決まった落札額の割合", "title_en": "Share of awards decided in March",
         "desc": per + "。1年で均等なら約8％です。", "rows": sorted(mins, key=lambda m: -m["march"]), "method": meth, "method_en": meth_en,
         "share_label": "ministry", "share_value": "march",
         "columns": [{"key": "ministry", "label": "府省", "label_en": "Ministry"}, {"key": "march", "label": "3月の割合", "label_en": "March share", "type": "num", "fmt": "pct", "bar": True},
                     {"key": "n", "label": "件数", "label_en": "Awards", "type": "num"}, {"key": "total", "label": "落札額（億円）", "label_en": "Total (100M JPY)", "type": "num", "fmt": "1"}]},
        {"id": "dep", "tab": "1つの役所頼み", "tab_en": "Dependence", "title": "受注の大半を1つの府省から得ている会社", "title_en": "Companies dependent on one ministry",
         "desc": per + "。受注5億円以上の会社のうち、最大の府省からの割合が高い順。", "rows": sorted(comp, key=lambda c: (-c["dep"], -c["total"])), "method": meth, "method_en": meth_en,
         "share_label": "company", "share_value": "dep", "trend": oc.trend(sorted(comp, key=lambda c: (-c["dep"], -c["total"])), "main", 100, "社", "社"),
         "columns": [{"key": "company", "label": "会社", "label_en": "Company"}, {"key": "main", "label": "主な府省", "label_en": "Main ministry"},
                     {"key": "dep", "label": "その府省の割合", "label_en": "Share", "type": "num", "fmt": "pct", "bar": True},
                     {"key": "total", "label": "受注額（億円）", "label_en": "Total (100M JPY)", "type": "num", "fmt": "1"}]},
        {"id": "total", "tab": "受注額", "tab_en": "Top winners", "title": "国からの受注額が多い会社", "title_en": "Largest government contractors",
         "desc": per + "の落札額の合計。", "rows": comp, "method": meth, "method_en": meth_en, "share_label": "company", "share_value": "total",
         "columns": [{"key": "company", "label": "会社", "label_en": "Company"}, {"key": "total", "label": "受注額（億円）", "label_en": "Total (100M JPY)", "type": "num", "fmt": "1", "bar": True},
                     {"key": "n", "label": "件数", "label_en": "Awards", "type": "num"}, {"key": "main", "label": "主な府省", "label_en": "Main ministry"},
                     {"key": "zuii", "label": "随意契約の割合", "label_en": "Negotiated share", "type": "num", "fmt": "pct"}]},
    ]
    meta = {"data_period": "%d〜%d年度" % (int(df["fy"].min()), fy_max),
            "headline": "国の同じ仕事を、ほかの会社が一度も取れずに同じ会社が3年度以上続けて落札している案件が%s件あります。最長は%d年度連続。" % (format(len(streak), ","), streak[0]["years"]),
            "headline_en": "%s government jobs were won by the same company for 3+ straight years with no other winner." % format(len(streak), ","),
            "stats": [{"label": "調べた落札", "label_en": "Awards", "value": len(df), "unit": "件"},
                      {"label": "3年以上同じ会社だけが落札", "label_en": "3+ year streaks", "value": len(streak), "unit": "件"},
                      {"label": "落札額の合計（直近5年度）", "label_en": "Total, last 5 FY", "value": float(r5["price"].sum()) / 1e12, "fmt": "1", "unit": "兆円"}],
            "sources": src}
    search = [{"n": c["company"], "s": c["main"], "k": [["受注額", "%.1f億円" % c["total"]], ["件数", "%d件" % c["n"]]]} for c in comp]
    oc.write(meta, R, search=search)


if __name__ == "__main__":
    oc.main(run)
