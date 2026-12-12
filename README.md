# Issuer Filing Review

Compare original and revised financial figures across annual reports. For example, FY 2024 operating profit was first reported as IDR 43,009 billion and later revised to IDR 41,471 billion. Both figures link to the relevant filing page.

## Run locally

Requires Python 3.12 and an internet connection for first setup.

```sh
./run
```

Open the localhost address printed by the command. Pick a metric and year, or set a filing cutoff to see what had been reported by that date. Search the filing passages for supporting context. Try “drop-cable accounting policy change” to find the explanation for the revision.

The first run downloads three issuer-published annual filings and verifies their checksums. The environment, PDF cache and SQLite database live beside the checkout. Later runs reuse the downloads. See [sources.json](sources.json) for the filing dates, URLs and pages used.

## How it works

- [filings.py](filings.py) reads selected audited statement rows and PDF pages. It builds a new database before replacing the previous one. Figures are stored as reported, in billions of rupiah.
- [review.py](review.py) looks up publication history in SQL and ranks source passages. The year-over-year comparison uses figures from the same filing when both are present.
- [app.py](app.py) serves the browser view on localhost. It shows citations alongside the original, revised and prior-year figures.

## Evaluation

```sh
../.venv/bin/python benchmark.py
../.venv/bin/python -m unittest -v
```

The benchmark uses 16 development questions and 24 held-out questions on this filing set. Keyword search and TF-IDF each found the expected page in the top three for 7 of 8 development searches and 6 of 8 held-out searches. Keyword search is the default after the development tie. The lookup passed 8 of 8 held-out value checks and returned no figure for all 8 unsupported requests.

Both search methods missed a definition query that mixed several unrelated terms and a paraphrase about withdrawing reliance on earlier reports. Search covers selected pages from three filings for one issuer. It returns passages for review. The app reports figures only for the six indexed metrics and the periods in those statements.
