"""Turns raw leads into one clean table, makes sample data, and computes the metrics."""
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

COLUMNS = ["lead_id", "name", "email", "phone", "source", "campaign", "stage",
           "owner", "city", "revenue", "created_on", "modified_on"]

CONVERTED_HINTS = ("customer", "won", "enrol", "convert", "closed won", "booked", "paid")
FRESH_HINTS = ("prospect", "new", "fresh", "open", "unassigned")

DIMENSIONS = {  # group-by key -> column / label
    "owner": ("owner", "Sales user"),
    "source": ("source", "Lead source"),
    "campaign": ("campaign", "Campaign"),
    "stage": ("stage", "Lead stage"),
    "city": ("city", "City"),
    "day": ("day", "Day"),
    "week": ("week", "Week"),
    "month": ("month", "Month"),
}
METRICS = {
    "leads": "Leads",
    "contacted": "Contacted",
    "converted": "Converted",
    "conversion_rate": "Conversion %",
    "contact_rate": "Contact %",
    "revenue": "Revenue",
}


def normalize(raw_leads, fields, tz_offset_hours=5.5):
    """raw_leads: list of {schema_name: value}. Returns the app's standard DataFrame."""
    rows = []
    for r in raw_leads:
        get = lambda k: r.get(fields.get(k) or "", None)
        name = " ".join(x for x in [get("first_name"), get("last_name")] if x) or "(no name)"
        rows.append({
            "lead_id": get("lead_id"), "name": name, "email": get("email"), "phone": get("phone"),
            "source": get("source"), "campaign": get("campaign"), "stage": get("stage"),
            "owner": get("owner"), "city": get("city"), "revenue": get("revenue"),
            "created_on": get("created_on"), "modified_on": get("modified_on"),
        })
    df = pd.DataFrame(rows, columns=COLUMNS)
    return finish(df, tz_offset_hours)


def finish(df, tz_offset_hours=0.0):
    df = df.copy()
    for c in ["source", "campaign", "stage", "owner", "city"]:
        df[c] = df[c].fillna("").astype(str).str.strip().replace("", "(not set)")
    df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce").fillna(0.0)
    for c in ["created_on", "modified_on"]:
        df[c] = pd.to_datetime(df[c], errors="coerce") + pd.Timedelta(hours=tz_offset_hours)
    df = df.dropna(subset=["created_on"]).drop_duplicates("lead_id")
    df["day"] = df["created_on"].dt.date
    df["week"] = df["created_on"].dt.to_period("W-SUN").dt.start_time.dt.date
    df["month"] = df["created_on"].dt.strftime("%Y-%m")
    return df.reset_index(drop=True)


def default_stage_groups(stages):
    converted = [s for s in stages if any(h in s.lower() for h in CONVERTED_HINTS)]
    fresh = [s for s in stages if any(h in s.lower() for h in FRESH_HINTS)]
    return converted, fresh


def add_flags(df, converted_stages, fresh_stages):
    df = df.copy()
    df["is_converted"] = df["stage"].isin(converted_stages)
    df["is_contacted"] = ~df["stage"].isin(fresh_stages)
    return df


def summarize(df, by=None):
    """Return a table of all metrics, optionally grouped by a column."""
    def agg(g):
        n = len(g)
        conv = int(g["is_converted"].sum())
        cont = int(g["is_contacted"].sum())
        return pd.Series({
            "leads": n, "contacted": cont, "converted": conv,
            "contact_rate": round(100 * cont / n, 1) if n else 0.0,
            "conversion_rate": round(100 * conv / n, 1) if n else 0.0,
            "revenue": float(g.loc[g["is_converted"], "revenue"].sum()),
        })
    if by is None:
        return agg(df)
    if df.empty:
        return pd.DataFrame(columns=[by] + list(METRICS))
    out = df.groupby(by, dropna=False).apply(agg, include_groups=False).reset_index()
    for c in ["leads", "contacted", "converted"]:
        out[c] = out[c].astype(int)
    return out


# ---------------------------------------------------------------- sample data
def sample_data(days=90, n=1800, seed=7):
    """Realistic sample leads so the app can be shown without a LeadSquared account."""
    rng = np.random.default_rng(seed)
    owners = ["Aisha Khan", "Rahul Mehta", "Omar Haddad", "Priya Nair", "Vikram Rao",
              "Sara Ali", "Karthik Reddy", "Fatima Noor"]
    skill = dict(zip(owners, [1.35, 1.1, 0.9, 1.25, 0.7, 1.0, 1.15, 0.8]))
    sources = {
        "Facebook Lead Ads": (["FB - Winter Offer", "FB - Retargeting", "FB - Brand Awareness"], 0.32, 0.8),
        "Google Ads": (["Google - Search Brand", "Google - Search Generic", "Google - PMax"], 0.25, 1.15),
        "Website": (["Organic", "Website - Pricing Page"], 0.16, 1.25),
        "WhatsApp": (["WhatsApp Click-to-Chat"], 0.11, 1.0),
        "Referral": (["Customer Referral"], 0.08, 1.8),
        "Walk-in": (["Branch Walk-in"], 0.08, 1.5),
    }
    cities = ["Dubai", "Abu Dhabi", "Sharjah", "Hyderabad", "Bengaluru", "Mumbai"]
    first = ["Ahmed", "Neha", "John", "Maria", "Ravi", "Layla", "Arjun", "Sofia", "Yusuf", "Ananya",
             "Daniel", "Meera", "Hassan", "Kavya", "Ali", "Pooja", "Tariq", "Riya", "Imran", "Divya"]
    last = ["Sharma", "Al Mansoori", "Fernandes", "Iyer", "Siddiqui", "Gupta", "Hussain", "Das",
            "Kapoor", "Rahman", "Joseph", "Patel", "Saleh", "Verma", "Menon"]

    now = datetime.now().replace(minute=0, second=0, microsecond=0)
    src_names = list(sources)
    src_p = np.array([sources[s][1] for s in src_names]); src_p /= src_p.sum()
    rows = []
    for i in range(n):
        # more leads on recent days and weekdays
        d = min(int(rng.triangular(0, 0, days * 1.05)), days - 1)
        created = now - timedelta(days=d, hours=int(rng.integers(0, 14)))
        if created.weekday() >= 5 and rng.random() < 0.35:
            created -= timedelta(days=2)
        src = rng.choice(src_names, p=src_p)
        camp = rng.choice(sources[src][0])
        owner = rng.choice(owners)
        q = sources[src][2] * skill[owner]
        r = rng.random()
        conv_p = min(0.09 * q, 0.35)
        age_factor = min(1.0, (d + 2) / 20)  # newer leads are less progressed
        if r < conv_p * age_factor:
            stage, rev = "Customer", round(float(rng.normal(42000, 15000)), -2)
        elif r < (conv_p + 0.12 * q) * age_factor:
            stage, rev = "Negotiation", 0
        elif r < (conv_p + 0.12 * q + 0.22) * age_factor:
            stage, rev = "Qualified", 0
        elif r < 0.78 * min(1.0, 0.5 + 0.5 * age_factor) * min(q, 1.1):
            stage, rev = rng.choice(["Contacted", "Contacted", "Not Interested"]), 0
        else:
            stage, rev = "Prospect", 0
        rows.append({
            "lead_id": f"SAMPLE-{i+1:05d}",
            "name": f"{rng.choice(first)} {rng.choice(last)}",
            "email": f"lead{i+1}@example.com", "phone": f"+9715{rng.integers(10**7, 10**8)}",
            "source": src, "campaign": camp, "stage": stage, "owner": owner,
            "city": rng.choice(cities), "revenue": max(rev, 0),
            "created_on": created, "modified_on": created + timedelta(hours=int(rng.integers(1, 200))),
        })
    return finish(pd.DataFrame(rows, columns=COLUMNS), 0.0)
