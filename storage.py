import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
import csv

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "papers.db"
CSV_PATH = BASE_DIR / "data" / "papers.csv"




def get_connection(db_path: str | Path = DB_PATH) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS papers (
            id INTEGER PRIMARY KEY,
            url TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            authors TEXT NOT NULL,
            abstract TEXT NOT NULL,
            keywords TEXT NOT NULL,
            publish_date TEXT NOT NULL,
            pdf_url TEXT NOT NULL,
            pdf_path TEXT NOT NULL DEFAULT '',
            fetched_at TEXT NOT NULL
        )
        """
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(papers)")}
    if "pdf_path" not in columns:
        conn.execute(
            "ALTER TABLE papers ADD COLUMN pdf_path TEXT NOT NULL DEFAULT ''"
        )
    conn.commit()


def save_papers(conn: sqlite3.Connection, papers: list[dict]) -> tuple[int, int]:
    inserted = 0
    skipped = 0
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for paper in papers:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO papers
                (url, title, authors, abstract, keywords, publish_date,
                 pdf_url, pdf_path, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                paper["url"],
                paper["title"],
                json.dumps(paper["authors"], ensure_ascii=False),
                paper["abstract"],
                json.dumps(paper["keywords"], ensure_ascii=False),
                paper["publish_date"],
                paper["pdf_url"],
                paper.get("pdf_path", ""),
                now,
            ),
        )
        if cur.rowcount==1:
            inserted+=1
        else:
            skipped+=1
            if paper.get("pdf_path"):
                conn.execute(
                    "UPDATE papers SET pdf_path = ? WHERE url = ?",
                    (paper["pdf_path"], paper["url"]),
                )


    conn.commit()
    return inserted, skipped

def export_csv(
    conn: sqlite3.Connection,
    csv_path: str | Path = CSV_PATH,
) -> int:
    rows = conn.execute(
        """
        SELECT title, authors, abstract, keywords, publish_date,
               url, pdf_url, pdf_path
        FROM papers
        ORDER BY id
        """
    ).fetchall()

    Path(csv_path).parent.mkdir(parents=True, exist_ok=True)

    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "title",
                "authors",
                "abstract",
                "keywords",
                "publish_date",
                "url",
                "pdf_url",
                "pdf_path",
            ],
        )
        writer.writeheader()

        for row in rows:
            item = dict(row)
            item["authors"] = "; ".join(json.loads(item["authors"]))
            item["keywords"] = "; ".join(json.loads(item["keywords"]))
            writer.writerow(item)

    return len(rows)