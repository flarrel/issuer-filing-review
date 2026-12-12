"""Look up audited values and rank evidence independently of the SQL answers."""

import re
import sqlite3

from sklearn.feature_extraction.text import TfidfVectorizer


def connect(path):
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def facts(connection, metric, year, cutoff=None):
    return connection.execute("""
        SELECT fact.*, filing.filed, filing.url FROM fact
        JOIN filing ON filing.id = fact.filing_id
        WHERE metric = ? AND year = ? AND (? IS NULL OR filed <= ?)
        ORDER BY filed, filing_id
    """, (metric, year, cutoff, cutoff)).fetchall()


def change(before, after):
    if before["unit"] != after["unit"] or before["metric"] != after["metric"]:
        raise ValueError("Compare the same metric and unit")
    delta = after["value"] - before["value"]
    return delta, (delta / abs(before["value"]) * 100 if before["value"] else None)


class Search:
    def __init__(self, connection):
        self.rows = {row["rowid"]: dict(row) for row in connection.execute("""
            SELECT passage.rowid, filing_id, page, body, url, filed
            FROM passage JOIN filing ON filing.id = passage.filing_id
            ORDER BY passage.rowid
        """)}
        self.vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        self.matrix = self.vectorizer.fit_transform(row["body"] for row in self.rows.values())

    def rank(self, connection, query, method, filing_id=None):
        if method == "keyword":
            words = re.findall(r"[^\W_]+", query.casefold())[:30]
            words = [word for word in dict.fromkeys(words) if len(word) > 2
                     and word not in self.vectorizer.get_stop_words()]
            if not words:
                return []
            expression = " OR ".join(f'"{word}"' for word in words)
            ids = connection.execute("""
                SELECT rowid FROM passage WHERE passage MATCH ?
                AND (? IS NULL OR filing_id = ?)
                ORDER BY bm25(passage), rowid LIMIT 80
            """, (expression, filing_id, filing_id))
            ranked = [self.rows[row[0]] for row in ids]
        else:
            scores = (self.matrix @ self.vectorizer.transform([query]).T).toarray().ravel()
            ranked = [row for score, row in sorted(zip(scores, self.rows.values(), strict=True),
                      key=lambda item: -item[0]) if score > 0
                      and (filing_id is None or row["filing_id"] == filing_id)]
        pages = {}
        for row in ranked:
            pages.setdefault((row["filing_id"], row["page"]), row)
            if len(pages) == 3:
                break
        return list(pages.values())
