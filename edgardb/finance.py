"""Keep reported observations immutable across vintages and compute at read time."""
from datetime import date
from decimal import Decimal
import re

from .store import read_snapshot

CONCEPTS = {
    "revenue": "RevenueFromContractWithCustomerExcludingAssessedTax Revenues SalesRevenueNet Revenue",
    "gross_profit": "GrossProfit",
    "operating_income": "OperatingIncomeLoss ProfitLossFromOperatingActivities",
    "net_income": "NetIncomeLoss ProfitLoss",
    "eps": "EarningsPerShareDiluted DilutedEarningsLossPerShare",
    "cash": "CashAndCashEquivalentsAtCarryingValue CashAndCashEquivalents",
    "assets": "Assets",
    "liabilities": "Liabilities",
    "equity": "StockholdersEquity EquityAttributableToOwnersOfParent Equity",
    "debt": "DebtCurrentAndNoncurrent Borrowings",
    "current_debt": "DebtCurrent CurrentBorrowings",
    "long_debt": "LongTermDebtNoncurrent NoncurrentBorrowings",
    "operating_cash_flow": "NetCashProvidedByUsedInOperatingActivities CashFlowsFromUsedInOperatingActivities",
    "capex": "PaymentsToAcquirePropertyPlantAndEquipment PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
}
STOCKS = {"assets", "liabilities", "cash", "equity", "debt", "current_debt", "long_debt"}
FIELDS = [m for m in CONCEPTS if m not in ("current_debt", "long_debt")] + ["free_cash_flow"]
RATIOS = ["revenue_growth", "gross_margin", "operating_margin", "net_margin", "roe", "debt_to_equity", "fcf_margin"]


def normalize(cik: int, payload: dict):
    for ns in ("us-gaap", "ifrs-full"):
        tags = payload.get("facts", {}).get(ns, {})
        for key, names in CONCEPTS.items():
            for priority, tag in enumerate(names.split()):
                for unit, rows in tags.get(tag, {}).get("units", {}).items():
                    for r in rows:
                        if r.get("form", "").removesuffix("/A") not in {"10-K", "10-Q", "20-F", "6-K"}:
                            continue
                        if not all(r.get(k) for k in ("filed", "end", "accn")):
                            continue
                        if type(r.get("val")) not in (float, int):
                            continue
                        number = Decimal(str(r["val"]))
                        if not number.is_finite() or abs(number)>Decimal("1e30"):
                            continue
                        if (key in STOCKS) == bool(r.get("start")):
                            continue
                        try:
                            filed, end = date.fromisoformat(r["filed"]), date.fromisoformat(r["end"])
                            start = date.fromisoformat(r["start"]) if r.get("start") else end
                            if start>end or end>filed or any(r[k]!=v.isoformat() for k,v in (("filed",filed),("end",end))) or (r.get("start") and r["start"]!=start.isoformat()):
                                continue
                            if not re.fullmatch(r"[A-Za-z0-9-]{1,64}",r["accn"]):
                                continue
                        except (ValueError, TypeError):
                            continue
                        yield (cik, key, ns+":"+tag, unit, r.get("start", ""), r["end"], r["filed"],
                               r["accn"], str(r["val"]), "companyfacts", priority)


def days(end: str, start: str) -> int:
    return (date.fromisoformat(end)-date.fromisoformat(start)).days+1


def statements(db, cik: int, period="annual", years=5, as_of="9999-12-31", currency="USD"):
    if period not in {"annual","quarterly"} or not 1<=years<=100 or not re.fullmatch(r"[A-Z]{3}",currency):
        raise ValueError("Invalid financial statement parameters")
    as_of = date.fromisoformat(as_of).isoformat()
    with read_snapshot(db):
        return _statements(db,cik,period,years,as_of,currency)


def _statements(db, cik, period, years, as_of, currency):
    # Comparative contexts can revise a prior end date. The original report
    # calendar decides period membership, never the later filing's fiscal label.
    reports = db.execute("""SELECT report,form FROM filing WHERE cik=? AND filed<=?
        AND report<>'' AND (form LIKE '10-K%' OR form LIKE '20-F%' OR form LIKE '10-Q%')
        AND report<=? ORDER BY report""", (cik, as_of, as_of)).fetchall()
    annual = {r[0] for r in reports if not r[1].startswith("10-Q")}
    ends = sorted({r[0] for r in reports})
    raw: dict = {}
    for r in db.execute("""SELECT * FROM fact WHERE cik=? AND filed<=? AND unit IN (?,?)
        AND end<=? AND end<=filed AND (start='' OR start<=end)
        ORDER BY filed DESC,priority,accession DESC,concept,start DESC""", (cik, as_of, currency, currency+"/shares", as_of)):
        if r["unit"] != (currency+"/shares" if r["metric"] == "eps" else currency):
            continue
        key = (r["metric"], r["end"], r["start"])
        raw.setdefault(key, r)
    series: dict = {}
    for (key, end, start), r in raw.items():
        series.setdefault((key, end), []).append(r)

    def read(row):
        a = row["accession"]
        return Decimal(row["val"]), [dict(accession=a, concept=row["concept"], filed=row["filed"],
            start=row["start"], end=row["end"], unit=row["unit"], value=row["val"], source=row["source"],
            url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{a.replace('-', '')}/{a}-index.htm")]

    result = []
    for i, end in enumerate(ends):
        if period == "annual" and end not in annual:
            continue
        values, sources = {}, {}
        for m in CONCEPTS:
            rows = series.get((m, end), [])
            for r in rows:
                if m in STOCKS or (330 <= days(end, r["start"]) <= 380 if period == "annual"
                                   else 75 <= days(end, r["start"]) <= 105):
                    values[m], sources[m] = read(r)
                    break
            if m in values or period == "annual" or m == "eps" or not i:
                continue
            prev = ends[i-1]
            if not 75 <= days(end, prev) <= 105:
                continue
            for r in rows:
                before = raw.get((m, prev, r["start"]))
                if before and before["concept"] == r["concept"] and 155 <= days(end, r["start"]) <= 380:
                    x, s = read(r)
                    y, t = read(before)
                    values[m], sources[m] = x-y, s+t
                    break

        def combine(key, left, right, op):
            if left in values and right in values:
                values[key] = op(values[left], values[right])
                sources[key] = sources[left]+sources[right]

        if "debt" not in values:
            combine("debt", "current_debt", "long_debt", lambda x, y:x+y)
        combine("free_cash_flow", "operating_cash_flow", "capex", lambda x, y:x-y)
        for ratio, num, den in [("gross_margin", "gross_profit", "revenue"), ("operating_margin", "operating_income", "revenue"),
                              ("net_margin", "net_income", "revenue"), ("fcf_margin", "free_cash_flow", "revenue"),
                              ("debt_to_equity", "debt", "equity")]:
            if values.get(den):
                combine(ratio, num, den, lambda x, y:x/y)
        for prior in reversed(result):
            gap = days(end, prior["end"])
            if 330 <= gap <= 380 and prior["values"].get("revenue") and "revenue" in values:
                values["revenue_growth"] = values["revenue"]/prior["values"]["revenue"]-1
                sources["revenue_growth"] = sources["revenue"]+prior["sources"]["revenue"]
                break
        if result and "net_income" in values and "equity" in values:
            prev = result[-1]
            gap = days(end, prev["end"])
            if (330 <= gap <= 380 if period == "annual" else 75 <= gap <= 105) and "equity" in prev["values"]:
                avg = (prev["values"]["equity"]+values["equity"])/2
                if avg:
                    values["roe"] = values["net_income"]/avg
                    sources["roe"] = sources["net_income"]+sources["equity"]+prev["sources"]["equity"]
        result.append(dict(end=end, values=values, sources=sources, currency=currency))
    for row in result:
        row["values"] = {m:float(row["values"][m]) if m in row["values"] else None for m in FIELDS+RATIOS}
    return result[::-1][:(years if period == "annual" else years*4)]
