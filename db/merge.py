"""
ConsultBae Task 1 - merge pipeline.

Ingests source1 (naukri_applicants), source2 (gig_workers) and source3
(cbnexus_contacts) into one SQLite database, matching the same person
across files even though no single ID is common to all three.

Matching strategy
------------------
- source1 (naukri) has BOTH email and phone.
- source2 (gig_workers) has ONLY email.
- source3 (cbnexus) has ONLY phone.
=> source1 is the "bridge": source2<->source1 links on email,
   source1<->source3 links on phone, and source2<->source3 links
   transitively through a shared source1 row.

We build this as a graph: every raw row is a node, an edge is drawn
between two rows that share a normalized email OR a normalized phone,
and each connected component becomes ONE merged person. This also
naturally absorbs same-source duplicates (e.g. a person who applied
twice on Naukri with a different email but the same phone).

Rows that share neither email nor phone with anything else become
single-source people (not an error - most gig_workers rows will be
single-source unless they also appear elsewhere).

Same-name-but-no-shared-key cases (e.g. two different "Deepak Nair"
rows in gig_workers with different emails/cities) are deliberately
NOT merged - that would be guessing. They're logged as a flagged
possible-duplicate for a human to review instead.

Run: python3 merge.py
"""
import csv
import json
import re
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE.parent / "data"
DB_PATH = BASE.parent / "consultbae.db"
SCHEMA_PATH = BASE / "schema.sql"
ISSUES_LOG = []  # collected data-quality issues, written to reports/data_issues_report.md


def log_issue(source, description, example=""):
    ISSUES_LOG.append({"source": source, "issue": description, "example": example})


# ---------------------------------------------------------------- cleaning
CITY_SYNONYMS = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "gurugram": "Gurgaon",
    "gurgaon": "Gurgaon",
    "new delhi": "New Delhi",
    "delhi ncr": "Delhi NCR",
    "delhi": "Delhi",
    "pune": "Pune",
    "noida": "Noida",
}


def norm_city(raw):
    if not raw:
        return None
    key = raw.strip().lower()
    return CITY_SYNONYMS.get(key, raw.strip().title())


def norm_email(raw):
    if not raw:
        return None
    e = raw.strip().lower()
    return e if "@" in e else None


def norm_phone(raw):
    """Strip +91 / leading 0 / spaces / dashes -> last 10 digits, or None."""
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if len(digits) >= 10:
        return digits[-10:]
    return None


def norm_skills(raw):
    if not raw:
        return set()
    return {s.strip().lower() for s in raw.split(",") if s.strip()}


DATE_FORMATS = [
    "%d-%m-%Y", "%Y-%m-%d", "%d %b %Y", "%m/%d/%Y", "%d/%m/%Y",
]


def parse_date(raw):
    if not raw:
        return None
    raw = raw.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    log_issue("naukri", f"Unparseable Applied Date format: '{raw}'", raw)
    return None


def norm_ctc(raw):
    """Current CTC column mixes raw annual rupees (417964) with CTC
    expressed in lakhs (4.2, meaning 4.2 lakh = 420000). Any value under
    100 is treated as lakhs; anything bigger is already annual rupees."""
    if not raw:
        return None
    try:
        val = float(raw)
    except ValueError:
        return None
    if val < 100:
        return int(round(val * 100000))
    return int(round(val))


def norm_rate(raw):
    """gig_workers 'rate' column mixes '1415/hr' and '15k/month'.
    Normalize everything to INR/hour, assuming 160 working hrs/month
    for the monthly figures (standard 8hr x ~20 working days)."""
    if not raw:
        return None
    raw = raw.strip().lower()
    m = re.match(r"([\d.]+)\s*(k?)\s*/\s*(hr|month)", raw)
    if not m:
        log_issue("gig_worker", f"Unparseable rate format: '{raw}'", raw)
        return None
    amount, k, unit = m.groups()
    amount = float(amount) * (1000 if k == "k" else 1)
    if unit == "hr":
        return round(amount, 2)
    return round(amount / 160, 2)  # month -> hour


# ---------------------------------------------------------------- loading
def try_fix_shifted_row(row, fieldnames):
    """source2 has one row where every value is rotated one column left
    (a classic CSV-writer bug). Detect it by rotating until the email
    slot actually contains '@', and recover the true row."""
    values = list(row.values())
    for shift in range(len(values)):
        rotated = values[shift:] + values[:shift]
        candidate = dict(zip(fieldnames, rotated))
        if candidate.get("email_id") and "@" in candidate["email_id"]:
            return candidate
    return None


def load_source1():
    rows = []
    seen_exact = set()
    with open(DATA / "source1_naukri_applicants.csv", encoding="utf-8") as f:
        for raw in csv.DictReader(f):
            sig = tuple(raw.values())
            if sig in seen_exact:
                log_issue("naukri", "Exact duplicate row (same values repeated)", raw["Full Name"])
                continue
            seen_exact.add(sig)

            phone = norm_phone(raw["Phone"])
            email = norm_email(raw["Email"])
            if not phone:
                log_issue("naukri", "Row with unparseable/missing phone", raw.get("Full Name", ""))

            rows.append({
                "source": "naukri",
                "full_name": raw["Full Name"].strip(),
                "email": email,
                "phone": phone,
                "city": norm_city(raw["City"]),
                "experience_years": float(raw["Experience (Years)"]) if raw["Experience (Years)"] else None,
                "current_ctc_annual_inr": norm_ctc(raw["Current CTC"]),
                "applied_date": parse_date(raw["Applied Date"]),
                "skills": norm_skills(raw["Skills"]),
                "raw": raw,
            })
    return rows


def load_source2():
    rows = []
    with open(DATA / "source2_gig_workers.csv", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        for raw in reader:
            if not any(v.strip() for v in raw.values() if v):
                log_issue("gig_worker", "Fully blank row", "")
                continue

            email = norm_email(raw["email_id"])
            if not email:
                fixed = try_fix_shifted_row(raw, fieldnames)
                if fixed:
                    log_issue(
                        "gig_worker",
                        "Row had columns shifted/rotated by one; realigned automatically",
                        f"realigned to {fixed['worker_name']} / {fixed['email_id']}",
                    )
                    raw = fixed
                    email = norm_email(raw["email_id"])
                else:
                    log_issue("gig_worker", "Row with unusable email_id, dropped", str(raw))
                    continue

            rows.append({
                "source": "gig_worker",
                "full_name": raw["worker_name"].strip(),
                "email": email,
                "phone": None,  # this source never has phone
                "city": norm_city(raw["location"]),
                "gig_rate_per_hour_inr": norm_rate(raw["rate"]),
                "gig_status": raw["status"].strip().lower() if raw["status"] else None,
                "skills": norm_skills(raw["skill_tags"]),
                "raw": raw,
            })
    return rows


def load_source3():
    rows = []
    with open(DATA / "source3_cbnexus_contacts.csv", encoding="utf-8") as f:
        for raw in csv.DictReader(f):
            if raw["Name"].strip().lower() == "name":
                log_issue("cbnexus", "Repeated header row embedded mid-file, skipped", "")
                continue

            phone = norm_phone(raw["Phone Number"])
            verified_raw = raw["Verified"].strip().lower()
            verified = "Y" if verified_raw in ("y", "yes") else "N"

            rows.append({
                "source": "cbnexus",
                "full_name": raw["Name"].strip().title(),
                "email": None,  # this source never has email
                "phone": phone,
                "city": norm_city(raw["City"]),
                "cb_verified": verified,
                "cb_projects_completed": int(raw["Projects Completed"]) if raw["Projects Completed"] else None,
                "skills": set(),
                "raw": raw,
            })
    return rows


# ---------------------------------------------------------------- matching
class UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def match_people(all_rows):
    """Union rows that share a normalized email or phone. Returns a list
    of merged-person dicts plus per-row resolution notes."""
    uf = UnionFind()
    for i, row in enumerate(all_rows):
        uf.parent.setdefault(i, i)
        if row["email"]:
            key = ("email", row["email"])
            uf.parent.setdefault(key, key)
            uf.union(i, key)
        if row.get("phone"):
            key = ("phone", row["phone"])
            uf.parent.setdefault(key, key)
            uf.union(i, key)

    groups = defaultdict(list)
    for i in range(len(all_rows)):
        groups[uf.find(i)].append(i)

    # flag same-name collisions that did NOT get linked by email/phone -
    # these are NOT auto-merged, just surfaced for human review
    by_name = defaultdict(list)
    for i, row in enumerate(all_rows):
        by_name[row["full_name"].strip().lower()].append(i)
    for name, idxs in by_name.items():
        roots = {uf.find(i) for i in idxs}
        if len(idxs) > 1 and len(roots) > 1:
            # one representative row per distinct final person, so the
            # report only shows genuinely UNMERGED people, not rows that
            # already got folded together via email/phone
            reps = {}
            for i in idxs:
                reps.setdefault(uf.find(i), i)
            log_issue(
                "cross-source",
                f"Same name '{all_rows[idxs[0]]['full_name']}' resolves to {len(roots)} DIFFERENT people "
                f"(no shared email/phone between them) - could be the same person or a coincidence. NOT auto-merged.",
                ", ".join(f"{all_rows[i]['source']}:{all_rows[i].get('email') or all_rows[i].get('phone')}" for i in reps.values()),
            )

    merged_people = []
    for idxs in groups.values():
        idxs = [i for i in idxs if isinstance(i, int)]
        if not idxs:
            continue
        merged_people.append(merge_group([all_rows[i] for i in idxs]))
    return merged_people


def merge_group(rows):
    sources = sorted({r["source"] for r in rows})
    # prefer the longest full name (handles "R. Verma" vs "Rohit Verma")
    full_name = max({r["full_name"] for r in rows}, key=len)
    email = next((r["email"] for r in rows if r.get("email")), None)
    phone = next((r["phone"] for r in rows if r.get("phone")), None)
    city = next((r["city"] for r in rows if r.get("city")), None)
    skills = set()
    for r in rows:
        skills |= r.get("skills", set())

    person = {
        "full_name": full_name,
        "email": email,
        "phone": phone,
        "city": city,
        "sources": ",".join(sources),
        "match_confidence": "high" if len(sources) > 1 else "single_source",
        "experience_years": next((r.get("experience_years") for r in rows if r.get("experience_years") is not None), None),
        "current_ctc_annual_inr": next((r.get("current_ctc_annual_inr") for r in rows if r.get("current_ctc_annual_inr")), None),
        "applied_date": next((r.get("applied_date") for r in rows if r.get("applied_date")), None),
        "gig_rate_per_hour_inr": next((r.get("gig_rate_per_hour_inr") for r in rows if r.get("gig_rate_per_hour_inr")), None),
        "gig_status": next((r.get("gig_status") for r in rows if r.get("gig_status")), None),
        "cb_verified": next((r.get("cb_verified") for r in rows if r.get("cb_verified")), None),
        "cb_projects_completed": next((r.get("cb_projects_completed") for r in rows if r.get("cb_projects_completed") is not None), None),
        "skills": ",".join(sorted(skills)),
        "_rows": rows,
    }
    return person


# ---------------------------------------------------------------- persist
def build_db():
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA_PATH.read_text())

    all_rows = load_source1() + load_source2() + load_source3()
    people = match_people(all_rows)

    for p in people:
        cur = conn.execute(
            """INSERT INTO people (full_name, email, phone, city, sources, match_confidence,
                experience_years, current_ctc_annual_inr, applied_date,
                gig_rate_per_hour_inr, gig_status, cb_verified, cb_projects_completed, skills)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (p["full_name"], p["email"], p["phone"], p["city"], p["sources"], p["match_confidence"],
             p["experience_years"], p["current_ctc_annual_inr"], p["applied_date"],
             p["gig_rate_per_hour_inr"], p["gig_status"], p["cb_verified"], p["cb_projects_completed"], p["skills"]),
        )
        person_id = cur.lastrowid
        for r in p["_rows"]:
            conn.execute(
                "INSERT INTO source_rows (source, raw_json, person_id) VALUES (?,?,?)",
                (r["source"], json.dumps(r["raw"]), person_id),
            )

    conn.commit()

    n_people = conn.execute("SELECT COUNT(*) FROM people").fetchone()[0]
    n_multi = conn.execute("SELECT COUNT(*) FROM people WHERE match_confidence='high'").fetchone()[0]
    print(f"Loaded {len(all_rows)} raw rows -> {n_people} unique people ({n_multi} matched across >=2 sources)")
    print(f"Data quality issues logged: {len(ISSUES_LOG)}")
    conn.close()
    return people


def write_issues_report():
    out = BASE.parent / "reports" / "data_issues_report.md"
    by_source = defaultdict(list)
    for i in ISSUES_LOG:
        by_source[i["source"]].append(i)

    lines = ["# Task 4 — Data Issues Report\n",
             "Generated automatically by `db/merge.py` from the issues it detected and handled while ingesting the 3 source files.\n"]
    for source, issues in by_source.items():
        lines.append(f"\n## {source} ({len(issues)} issues)\n")
        for i, issue in enumerate(issues, 1):
            lines.append(f"{i}. **{issue['issue']}**" + (f" — e.g. `{issue['example']}`" if issue['example'] else ""))
    out.write_text("\n".join(lines))
    print(f"Wrote {out}")


if __name__ == "__main__":
    build_db()
    write_issues_report()
