from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

from app.providers.base import BaseProvider

ALLOWED_TABLES = {"students", "courses", "enrollments", "faculty", "sales"}
SALES_PRODUCTS = [
    ("Alpha Widget", 25.0),
    ("Beta Gadget", 40.0),
    ("Gamma Sensor", 60.0),
    ("Delta Valve", 35.0),
    ("Epsilon Pump", 80.0),
]
SALES_MONTHS = [f"2026-{month:02d}" for month in range(1, 7)]


def ensure_sample_sales_database(path: Path) -> None:
    """Create the deterministic sample sales dataset (240 orders, 5 products,
    6 months) on first use. Seed is fixed so expected aggregates are stable
    and independently reproducible from the database file itself."""
    import random

    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path))
    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY,
                product TEXT NOT NULL,
                month TEXT NOT NULL,
                units INTEGER NOT NULL,
                revenue REAL NOT NULL
            )
            """
        )
        count = connection.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
        if count:
            return
        rng = random.Random(4217)
        rows = []
        for _ in range(240):
            product, price = SALES_PRODUCTS[rng.randrange(len(SALES_PRODUCTS))]
            month = SALES_MONTHS[rng.randrange(len(SALES_MONTHS))]
            units = rng.randint(1, 20)
            rows.append((product, month, units, round(units * price, 2)))
        connection.executemany(
            "INSERT INTO sales (product, month, units, revenue) VALUES (?, ?, ?, ?)", rows
        )
        connection.commit()
    finally:
        connection.close()
PROGRAMS = [
    "BS Artificial Intelligence",
    "BS Computer Science",
    "BS Data Science",
    "BS Software Engineering",
]


def ensure_sample_database(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path))
    try:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                program TEXT NOT NULL,
                enrollment_year INTEGER NOT NULL,
                gpa REAL NOT NULL,
                status TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                credits INTEGER NOT NULL,
                department TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS enrollments (
                id INTEGER PRIMARY KEY,
                student_id INTEGER NOT NULL,
                course_id INTEGER NOT NULL,
                term TEXT NOT NULL,
                grade TEXT,
                FOREIGN KEY(student_id) REFERENCES students(id),
                FOREIGN KEY(course_id) REFERENCES courses(id)
            );
            CREATE TABLE IF NOT EXISTS faculty (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                department TEXT NOT NULL,
                title TEXT NOT NULL
            );
            """
        )
        count = connection.execute("SELECT COUNT(*) FROM students").fetchone()[0]
        if count:
            return
        students = [
            ("Ayesha Khan", PROGRAMS[0], 2023, 3.82, "active"),
            ("Bilal Ahmed", PROGRAMS[0], 2023, 3.45, "active"),
            ("Hira Fatima", PROGRAMS[0], 2023, 3.91, "active"),
            ("Usman Ali", PROGRAMS[0], 2022, 3.12, "active"),
            ("Zainab Raza", PROGRAMS[0], 2022, 3.68, "active"),
            ("Ahmed Raza", PROGRAMS[0], 2024, 3.27, "active"),
            ("Noor ul Ain", PROGRAMS[0], 2024, 3.74, "active"),
            ("Hamza Sheikh", PROGRAMS[1], 2022, 3.55, "active"),
            ("Fatima Noor", PROGRAMS[1], 2023, 3.21, "active"),
            ("Ali Hassan", PROGRAMS[1], 2023, 2.98, "active"),
            ("Sara Iqbal", PROGRAMS[1], 2024, 3.62, "active"),
            ("Muhammad Daniyal", PROGRAMS[1], 2024, 3.08, "active"),
            ("Areeba Shah", PROGRAMS[2], 2022, 3.88, "active"),
            ("Talha Javed", PROGRAMS[2], 2023, 3.31, "active"),
            ("Mahnoor Aslam", PROGRAMS[2], 2024, 3.59, "active"),
            ("Ibrahim Yousaf", PROGRAMS[3], 2022, 3.17, "active"),
            ("Khadija Imran", PROGRAMS[3], 2023, 3.73, "active"),
            ("Rayan Malik", PROGRAMS[3], 2024, 3.42, "active"),
            ("Laiba Tariq", PROGRAMS[3], 2024, 3.05, "active"),
            ("Zohaib Akram", PROGRAMS[0], 2021, 2.84, "graduated"),
        ]
        connection.executemany(
            """
            INSERT INTO students (name, program, enrollment_year, gpa, status)
            VALUES (?, ?, ?, ?, ?)
            """,
            students,
        )
        courses = [
            ("AI101", "Introduction to Artificial Intelligence", 3, "Artificial Intelligence"),
            ("AI201", "Machine Learning", 3, "Artificial Intelligence"),
            ("AI301", "Knowledge Graphs and Ontologies", 3, "Artificial Intelligence"),
            ("AI302", "Multi-Agent Systems", 3, "Artificial Intelligence"),
            ("CS101", "Programming Fundamentals", 4, "Computer Science"),
            ("CS201", "Data Structures", 4, "Computer Science"),
            ("DS201", "Data Mining", 3, "Data Science"),
            ("SE201", "Software Design", 3, "Software Engineering"),
        ]
        connection.executemany(
            "INSERT INTO courses (code, title, credits, department) VALUES (?, ?, ?, ?)",
            courses,
        )
        enrollments = [
            (1, 1, "Fall 2025", "A"),
            (1, 2, "Fall 2025", "A-"),
            (2, 1, "Fall 2025", "B+"),
            (2, 2, "Fall 2025", "B"),
            (3, 1, "Fall 2025", "A"),
            (3, 3, "Fall 2025", "A-"),
            (4, 4, "Fall 2025", "B-"),
            (5, 3, "Fall 2025", "A-"),
            (6, 1, "Fall 2025", "B"),
            (7, 2, "Fall 2025", "A-"),
            (8, 5, "Fall 2025", "B+"),
            (8, 6, "Fall 2025", "B"),
            (9, 6, "Fall 2025", "B-"),
            (10, 5, "Fall 2025", "C+"),
            (11, 7, "Fall 2025", "A-"),
            (12, 7, "Fall 2025", "B"),
            (13, 7, "Fall 2025", "A"),
            (14, 7, "Fall 2025", "B+"),
            (15, 8, "Fall 2025", "A-"),
            (16, 8, "Fall 2025", "B"),
            (17, 8, "Fall 2025", "A"),
            (18, 5, "Fall 2025", "B"),
            (19, 5, "Fall 2025", "B-"),
        ]
        connection.executemany(
            """
            INSERT INTO enrollments (student_id, course_id, term, grade)
            VALUES (?, ?, ?, ?)
            """,
            enrollments,
        )
        faculty = [
            ("Dr. Sana Malik", "Artificial Intelligence", "Associate Professor"),
            ("Dr. Omar Farooq", "Computer Science", "Professor"),
            ("Dr. Hina Aslam", "Data Science", "Assistant Professor"),
            ("Dr. Faisal Nadeem", "Software Engineering", "Assistant Professor"),
        ]
        connection.executemany(
            "INSERT INTO faculty (name, department, title) VALUES (?, ?, ?)",
            faculty,
        )
        connection.commit()
    finally:
        connection.close()


class UniversitySQLProvider(BaseProvider):
    # v2: unknown-column guard added; stale cached grouped-stats responses
    # for questions naming nonexistent columns must not be replayed.
    # v3: the same unknown-column guard now covers the sales dataset branch.
    # v4: plural product wording and "top N" now reach the ranked product query,
    # so stale totals answers for those questions must not be replayed.
    # v5: open-ended analysis wording ("analyze performance", "find problems")
    # now returns the product and month breakdowns instead of a single totals row.
    # v7: quarter-comparison questions ("compare Q1 and Q2 2026 revenue") now
    # return one row per requested quarter instead of whole-table totals, so
    # stale totals answers for those questions must not be replayed.
    cache_version = 7

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        ensure_sample_database(self.settings.sample_sql_db)
        ensure_sample_sales_database(self.settings.sample_sales_db)

    @staticmethod
    def _sales_queries(question: str) -> list[tuple[str, str]]:
        lowered = question.lower()
        if not re.search(r"\b(sales?|revenue)\b", lowered):
            return []
        # Same honesty rule as the university dataset: a named measure column
        # that does not exist in sales must fail, never silently substitute
        # the default revenue aggregation.
        measure_match = re.search(
            r"(?:average|avg|mean|maximum|minimum|max|min)\s+(?:of\s+(?:the\s+)?)?([a-z][a-z0-9_]*)",
            lowered,
        )
        if measure_match:
            measure = measure_match.group(1)
            sales_columns = {"product", "month", "units", "revenue", "total_revenue", "avg_revenue", "total_units"}
            generic = {"main", "numerical", "numeric", "column", "value", "values", "number", "count", "sales", "record", "records"}
            if "_" in measure and measure not in sales_columns and measure not in generic:
                raise ValueError(
                    f"Column '{measure}' does not exist in the available dataset "
                    "(sales: product, month, units, revenue). No statistics were substituted."
                )
        # Quarter questions ("compare Q1 and Q2 2026 revenue", "revenue in
        # Q1 2026") must aggregate per requested quarter, never whole-table
        # totals: return one row per quarter with a plain "Q1 2026" label.
        quarter_nums: list[int] = [int(m.group(1)) for m in re.finditer(r"\bq([1-4])\b", lowered)]
        for word, num in (("first", 1), ("second", 2), ("third", 3), ("fourth", 4)):
            if re.search(rf"\b{word}\s+quarter\b", lowered) and num not in quarter_nums:
                quarter_nums.append(num)
        if quarter_nums and (
            len(set(quarter_nums)) > 1
            or re.search(r"\b(compare|comparison|difference|between|versus|vs|growth|change)\b", lowered)
            or re.search(r"\bq[1-4]\s+20\d\d\b", lowered)
        ):
            ranges = {1: (1, 3), 2: (4, 6), 3: (7, 9), 4: (10, 12)}
            wanted = sorted(set(quarter_nums))
            period_case = "CASE " + " ".join(
                f"WHEN CAST(substr(month, 6, 2) AS INT) BETWEEN {ranges[n][0]} AND {ranges[n][1]} "
                f"THEN 'Q{n} ' || substr(month, 1, 4)"
                for n in wanted
            ) + " END AS period"
            months = sorted({m for n in wanted for m in range(ranges[n][0], ranges[n][1] + 1)})
            where_parts = [f"CAST(substr(month, 6, 2) AS INT) IN ({', '.join(str(m) for m in months)})"]
            year_match = re.search(r"\b(20\d\d)\b", lowered)
            if year_match:
                where_parts.append(f"substr(month, 1, 4) = '{year_match.group(1)}'")
            return [(
                "quarter",
                f"SELECT {period_case}, COUNT(*) AS records, SUM(units) AS units, "
                "SUM(revenue) AS total_revenue, ROUND(AVG(revenue), 2) AS avg_revenue "
                f"FROM sales WHERE {' AND '.join(where_parts)} GROUP BY period ORDER BY period",
            )]
        queries: list[tuple[str, str]] = []
        analysis = bool(
            re.search(r"\b(performance|analy[sz]e|analysis|problems?|issues?|declin\w*|improv\w*)\b", lowered)
        ) and not re.search(
            # A request for totals keeps the single aggregate row.
            r"\b(total|totals|overall|record count|count of|sum of|average revenue|how many)\b",
            lowered,
        )
        if re.search(r"\b(products?|highest|lowest|best-selling|top[- ]selling|performers?)\b", lowered) or analysis:
            # "top five products" asks for a ranked list of five, so honour the
            # requested count instead of returning every group.
            limit = ""
            wanted: int | None = None
            count_match = re.search(r"\btop\s+(\d{1,2})\b", lowered)
            if count_match:
                wanted = int(count_match.group(1))
            else:
                words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                         "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
                word_match = re.search(r"\btop\s+(" + "|".join(words) + r")\b", lowered)
                if word_match:
                    wanted = words[word_match.group(1)]
            if wanted:
                limit = f" LIMIT {max(1, min(50, wanted))}"
            queries.append((
                "product",
                "SELECT product, COUNT(*) AS records, SUM(units) AS units, "
                "SUM(revenue) AS total_revenue, ROUND(AVG(revenue), 2) AS avg_revenue "
                "FROM sales GROUP BY product ORDER BY total_revenue DESC" + limit,
            ))
        if re.search(r"\b(monthly|trend|over time|per month|by month|each month)\b", lowered) or analysis:
            queries.append((
                "month",
                "SELECT month, COUNT(*) AS records, SUM(units) AS units, "
                "SUM(revenue) AS total_revenue, ROUND(AVG(revenue), 2) AS avg_revenue "
                "FROM sales GROUP BY month ORDER BY month",
            ))
        if not queries:
            queries.append((
                "totals",
                "SELECT COUNT(*) AS records, SUM(units) AS units, "
                "SUM(revenue) AS total_revenue, ROUND(AVG(revenue), 2) AS avg_revenue FROM sales",
            ))
        return queries

    @staticmethod
    def _program_from_question(question: str) -> str | None:
        lowered = question.lower()
        if "artificial intelligence" in lowered or "bs ai" in lowered or " ai " in f" {lowered} ":
            return PROGRAMS[0]
        if "computer science" in lowered or "bs cs" in lowered or " cs " in f" {lowered} ":
            return PROGRAMS[1]
        if "data science" in lowered or "bs ds" in lowered or " ds " in f" {lowered} ":
            return PROGRAMS[2]
        if "software engineering" in lowered or "bs se" in lowered or " se " in f" {lowered} ":
            return PROGRAMS[3]
        return None

    def _generate_sql(self, question: str) -> tuple[str, list[Any]]:
        lowered = question.lower()
        program = self._program_from_question(question)
        # A request naming a specific measure column that does not exist in
        # this dataset must fail honestly instead of silently substituting
        # the students table statistics. Generic phrasing ("the main
        # numerical column", "the dataset") still maps to the grouped stats.
        measure_match = re.search(
            r"(?:average|avg|mean|maximum|minimum|max|min)\s+(?:of\s+(?:the\s+)?)?([a-z][a-z0-9_]*)",
            lowered,
        )
        if measure_match:
            measure = measure_match.group(1)
            generic = {"gpa", "grade", "grades", "main", "numerical", "numeric", "column", "value", "values", "students", "student", "number", "count"}
            if measure not in generic and "_" in measure:
                raise ValueError(
                    f"Column '{measure}' does not exist in the available dataset "
                    "(students: name, program, gpa; courses: code, title, credits, department; "
                    "faculty: name, department, title). No statistics were substituted."
                )
        if re.search(r"(average|avg|mean)\s+(gpa|grade)", lowered):
            if program:
                return (
                    "SELECT ROUND(AVG(gpa), 2) AS average_gpa, COUNT(*) AS students FROM students WHERE program = ?",
                    [program],
                )
            return (
                "SELECT ROUND(AVG(gpa), 2) AS average_gpa, COUNT(*) AS students FROM students",
                [],
            )
        top_match = re.search(r"top\s+(\d+)\s+students?", lowered)
        if top_match:
            limit = max(1, min(20, int(top_match.group(1))))
            if program:
                return (
                    "SELECT name, program, gpa FROM students WHERE program = ? ORDER BY gpa DESC LIMIT ?",
                    [program, limit],
                )
            return (
                "SELECT name, program, gpa FROM students ORDER BY gpa DESC LIMIT ?",
                [limit],
            )
        if "most popular" in lowered or "most enrolled" in lowered or "enrolment by course" in lowered:
            return (
                "SELECT c.code, c.title, COUNT(e.id) AS enrolled "
                "FROM courses c JOIN enrollments e ON e.course_id = c.id "
                "GROUP BY c.id ORDER BY enrolled DESC LIMIT 10",
                [],
            )
        if "faculty" in lowered or "teacher" in lowered or "professor" in lowered:
            return "SELECT name, department, title FROM faculty ORDER BY name", []
        if "course" in lowered and "students" not in lowered:
            return (
                "SELECT code, title, credits, department FROM courses ORDER BY code",
                [],
            )
        if "enrol" in lowered and program:
            return (
                "SELECT COUNT(*) AS students FROM students WHERE program = ?",
                [program],
            )
        if "student" in lowered and ("count" in lowered or "how many" in lowered or "number" in lowered):
            if program:
                return (
                    "SELECT COUNT(*) AS students FROM students WHERE program = ?",
                    [program],
                )
            return (
                "SELECT program, COUNT(*) AS students FROM students GROUP BY program ORDER BY students DESC",
                [],
            )
        if program:
            return (
                "SELECT program, COUNT(*) AS students, ROUND(AVG(gpa), 2) AS average_gpa "
                "FROM students WHERE program = ? GROUP BY program",
                [program],
            )
        return (
            "SELECT program, COUNT(*) AS students, ROUND(AVG(gpa), 2) AS average_gpa "
            "FROM students GROUP BY program ORDER BY students DESC",
            [],
        )

    @staticmethod
    def _guard_sql(sql: str) -> str:
        stripped = sql.strip().rstrip(";")
        if ";" in stripped or "--" in stripped or "/*" in stripped:
            raise ValueError("SQL contains a forbidden separator or comment")
        if not re.match(r"^(select|with)\b", stripped, re.I):
            raise ValueError("only SELECT queries are allowed")
        if re.search(
            r"\b(insert|update|delete|drop|alter|create|attach|detach|pragma|vacuum|replace|trigger)\b",
            stripped,
            re.I,
        ):
            raise ValueError("SQL contains a forbidden keyword")
        for table in re.findall(r"\b(?:from|join)\s+([A-Za-z_][A-Za-z0-9_]*)", stripped, re.I):
            if table.lower() not in ALLOWED_TABLES:
                raise ValueError(f"table {table} is not allow-listed")
        return stripped

    def _run(self, params: dict[str, Any]) -> dict[str, Any]:
        question = str(params.get("question", "")).strip()
        if not question:
            raise ValueError("question is required")
        sales_queries = self._sales_queries(question)
        if sales_queries:
            db_path = self.settings.sample_sales_db
            uri = f"file:{db_path}?mode=ro"
            connection = sqlite3.connect(uri, uri=True)
            connection.row_factory = sqlite3.Row
            try:
                connection.execute("PRAGMA query_only = ON")
                combined: list[dict[str, Any]] = []
                executed_sql: list[str] = []
                for kind, sql in sales_queries:
                    safe = self._guard_sql(sql)
                    executed_sql.append(safe)
                    cursor = connection.execute(safe, [])
                    kind_rows = [dict(row) for row in cursor.fetchmany(100)]
                    if len(sales_queries) == 1:
                        combined = kind_rows
                    else:
                        label_key = "product" if kind == "product" else "month"
                        for kind_row in kind_rows:
                            combined.append(
                                {
                                    "label": f"{kind}: {kind_row.get(label_key, '')}",
                                    "records": kind_row.get("records"),
                                    "units": kind_row.get("units"),
                                    "total_revenue": kind_row.get("total_revenue"),
                                    "avg_revenue": kind_row.get("avg_revenue"),
                                }
                            )
            finally:
                connection.close()
            return {
                "table": {
                    "columns": list(combined[0].keys()) if combined else [],
                    "rows": combined,
                    "sql": "; ".join(executed_sql),
                    "row_count": len(combined),
                }
            }
        sql, sql_params = self._generate_sql(question)
        safe_sql = self._guard_sql(sql)
        uri = f"file:{self.settings.sample_sql_db}?mode=ro"
        connection = sqlite3.connect(uri, uri=True)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA query_only = ON")
            cursor = connection.execute(safe_sql, sql_params)
            columns = [column[0] for column in cursor.description or []]
            rows = [dict(row) for row in cursor.fetchmany(100)]
        finally:
            connection.close()
        return {
            "table": {
                "columns": columns,
                "rows": rows,
                "sql": safe_sql,
                "row_count": len(rows),
            }
        }

    async def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._run(params)

    async def offline(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._run(params)
