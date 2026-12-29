from edgardb import EdgarDB

db = EdgarDB()
apple = db.company("AAPL")
for row in apple.financials(period="annual", years=5):
    print(row["end"], row["values"]["free_cash_flow"], row["sources"].get("free_cash_flow"))
for result in db.search("artificial intelligence", form="10-K")["items"]:
    print(result["ticker"], result["excerpt"], result["url"])
print(apple.compare(form="10-K", years=[2024, 2025])["changes"])
