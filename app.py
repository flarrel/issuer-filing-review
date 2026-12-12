"""Local browser and command line for reviewing issuer filings."""

import argparse
from contextlib import closing
from datetime import date
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from filings import DATA, build, download, sources
from review import Search, change, connect, facts


METRICS = {
    "operating_profit": "Operating profit",
    "revenue": "Revenue",
    "profit_before_tax": "Profit before income tax",
    "profit": "Profit for the year",
    "depreciation": "Depreciation and amortization expense",
    "operating_cash": "Net cash from operations",
}
DEFAULT_METHOD = "keyword"
STYLE = """
:root{color-scheme:light;background:#f6f5ef;color:#142a29;font:16px system-ui}
body{max-width:1050px;margin:auto;padding:2.8rem clamp(1rem,4vw,3rem)}
h1{font-family:Georgia,serif;font-weight:500;font-size:clamp(2.5rem,6vw,4.5rem);margin:0}
h2{font-size:1.3rem;margin:0 0 1rem}
p{line-height:1.5} a{color:#205e51;text-underline-offset:3px}
section{background:#fff;border:1px solid #d9ded4;border-radius:12px;padding:1.25rem;margin:1rem 0}
form,.summary{display:flex;gap:.8rem;align-items:end;flex-wrap:wrap}
label{display:grid;gap:.35rem;font-size:.88rem;font-weight:600}
input,select,button{font:inherit;border-radius:6px;padding:.58rem;border:1px solid #9da9a0;background:#fff;color:inherit}
button{background:#205e51;color:white;font-weight:600;cursor:pointer}
.search{flex:1;min-width:min(100%, 22rem)}
.summary div{flex:1;min-width:12rem;background:#edf3ec;padding:.85rem;border-radius:8px}
.summary strong{display:block;margin:.3rem 0;font-size:1.35rem;font-variant-numeric:tabular-nums}
table{width:100%;border-collapse:collapse;text-align:left}
th,td{padding:.55rem .35rem;border-bottom:1px solid #d9ded4}
td:nth-child(2){font-variant-numeric:tabular-nums}
details{margin-top:1rem} summary{cursor:pointer}
article{padding:.75rem 0;border-top:1px solid #d9ded4}
article p{margin:.45rem 0;color:#344d46}
small,.muted{color:#4e635b}
"""


def source_link(row):
    return f'<a href="{escape(row["url"], quote=True)}#page={row["page"]}">FY {row["filing_id"]} filing, p. {row["page"]}</a>'


def select(name, values, selected):
    return f'<select name="{name}">' + "".join(
        f'<option value="{k}"{" selected" if k == selected else ""}>{escape(label)}</option>'
        for k, label in values.items()
    ) + "</select>"


def value_cards(original, latest, previous):
    cards = []
    for name, row in (("First published", original), ("Latest available", latest)):
        cards.append(f'<div>{name}<strong>{row["value"]:,}</strong>{source_link(row)}</div>')
    delta, _ = change(original, latest)
    cards.append(f'<div>Revision<strong>{delta:+,}</strong>Latest minus first published</div>')
    if previous is not None:
        yoy, pct = change(previous, latest)
        percent = f" ({pct:+.1f}%)" if pct is not None else ""
        cards.append(f'<div>Year over year<strong>{yoy:+,}{percent}</strong>{source_link(previous)}</div>')
    return '<div class="summary">' + "".join(cards) + '</div>'


def render(connection, index, params):
    metric = params.get("metric", "operating_profit")
    year_text = params.get("year", "2024")
    year = int(year_text) if year_text.isascii() and year_text.isdecimal() and len(year_text) == 4 else 0
    cutoff = params.get("asof", "")
    query = params.get("q", "drop-cable accounting policy change")[:220]
    filing = params.get("filing", "2025")
    valid_filings = {"": "All filings", **{item["id"]: f'FY {item["id"]}' for item in sources()}}
    if filing not in valid_filings:
        filing = ""
    error = ""
    if cutoff:
        try:
            if date.fromisoformat(cutoff).isoformat() != cutoff:
                raise ValueError
        except ValueError:
            error = "Enter a valid filing cutoff date."
    history = facts(connection, metric, year, cutoff or None) if not error else []
    contents = f'<p>{error or "No supported figure for that metric, year, and filing cutoff."}</p>'
    if history:
        latest = history[-1]
        previous = next((row for row in facts(connection, metric, year - 1, cutoff or None)
                         if row["filing_id"] == latest["filing_id"] and row["unit"] == latest["unit"]), None)
        values = value_cards(history[0], latest, previous)
        rows = "".join(
            f'<tr><td>{row["filed"]}</td><td>{row["value"]:,}</td><td>{source_link(row)}</td></tr>'
            for row in history
        )
        contents = f"""<p class="muted">FY {year} · {escape(latest["unit"])}</p>
        {values}<details><summary>Filing history</summary><table>
        <thead><tr><th>Filed</th><th>Figure</th><th>Source</th></tr></thead><tbody>{rows}</tbody>
        </table></details>"""
    results = index.rank(connection, query, DEFAULT_METHOD, filing or None) if query.strip() else []
    evidence = "".join(
        f'<article>{source_link(row)}<p>{escape(row["body"][:550])}…</p></article>' for row in results
    )
    if not evidence:
        evidence = '<p class="muted">No matching passages. Try a phrase from the filing.</p>'
    years = {str(y): str(y) for y in range(2021, 2026)}
    return f"""<!doctype html>
    <html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Issuer Filing Review</title><style>{STYLE}</style></head><body>
    <main><h1>Issuer Filing Review</h1><p class="muted">Telkom Indonesia · Annual Form 20-F filings</p>
    <section><h2>Compare reported figures</h2><form>
    <label>Metric{select("metric", METRICS, metric)}</label>
    <label>Fiscal year{select("year", years, year_text)}</label>
    <label>Filed on or before<input name="asof" type="date" value="{escape(cutoff, quote=True)}"></label>
    <input name="q" type="hidden" value="{escape(query, quote=True)}">
    <input name="filing" type="hidden" value="{escape(filing, quote=True)}">
    <button>Compare</button></form>{contents}</section>
    <section><h2>Search filing passages</h2><form>
    <label class="search">Search terms<input name="q" maxlength="220" value="{escape(query, quote=True)}"></label>
    <label>Filing{select("filing", valid_filings, filing)}</label>
    <input name="metric" type="hidden" value="{escape(metric, quote=True)}">
    <input name="year" type="hidden" value="{escape(year_text, quote=True)}">
    <input name="asof" type="hidden" value="{escape(cutoff, quote=True)}">
    <button>Search</button></form>{evidence}</section></main></body></html>"""


def server(database, port):
    with closing(connect(database)) as connection:
        index = Search(connection)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path != "/":
                self.send_error(404)
                return
            try:
                params = {key: items[-1] for key, items in
                          parse_qs(url.query, keep_blank_values=True, max_num_fields=12).items()}
            except ValueError:
                self.send_error(400)
                return
            with closing(connect(database)) as connection:
                content = render(connection, index, params).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as http:
        print(f"http://127.0.0.1:{http.server_port}", flush=True)
        http.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["prepare", "serve", "demo"])
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    database = args.data / "review.sqlite"
    if args.command in ("prepare", "demo"):
        download(args.data / "raw")
        build(args.data / "raw", database)
    if args.command in ("serve", "demo"):
        server(database, args.port)


if __name__ == "__main__":
    main()
