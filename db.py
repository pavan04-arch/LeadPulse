"""Lead database shared by the intake API (api.py) and the Streamlit app.

SQLite by default (a file next to the app). Set DATABASE_URL to a Postgres URL when hosting.
"""
import json
import os
import uuid
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import (Column, DateTime, Float, MetaData, String, Table, Text, Boolean,
                        create_engine, func, insert, or_, select, update)

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

DB_URL = os.getenv("DATABASE_URL") or "sqlite:///" + os.path.join(os.path.dirname(os.path.abspath(__file__)), "leadpulse.db")
if DB_URL.startswith("postgres://"):  # some hosts give this older prefix
    DB_URL = DB_URL.replace("postgres://", "postgresql://", 1)
engine = create_engine(DB_URL, pool_pre_ping=True,
                       connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {})

STAGES = ["New", "Contacted", "Qualified", "Negotiation", "Customer", "Not Interested"]

md = MetaData()
leads = Table(
    "leads", md,
    Column("id", String(36), primary_key=True),
    Column("name", String(200)), Column("email", String(200), index=True),
    Column("phone", String(50), index=True), Column("city", String(100)),
    Column("source", String(100)), Column("campaign", String(200)),
    Column("medium", String(100)), Column("ad_name", String(200)), Column("form_name", String(200)),
    Column("message", Text),
    Column("stage", String(50), default="New"), Column("owner", String(100)),
    Column("revenue", Float, default=0.0),
    Column("external_id", String(100), unique=True),
    Column("created_on", DateTime), Column("modified_on", DateTime),
    Column("raw", Text),
)
users = Table(
    "users", md,
    Column("name", String(100), primary_key=True),
    Column("active", Boolean, default=True),
    Column("added_on", DateTime),
)
events = Table(
    "lead_events", md,
    Column("id", String(36), primary_key=True),
    Column("lead_id", String(36), index=True),
    Column("at", DateTime), Column("by", String(100)),
    Column("kind", String(50)), Column("detail", Text),
)
md.create_all(engine)


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)  # stored as UTC


def _event(conn, lead_id, kind, detail, by="system"):
    conn.execute(insert(events).values(id=str(uuid.uuid4()), lead_id=lead_id, at=now(), by=by,
                                       kind=kind, detail=detail))


# ------------------------------------------------------------------ team
def team(active_only=True):
    with engine.connect() as c:
        q = select(users.c.name, users.c.active).order_by(users.c.name)
        rows = c.execute(q).all()
    return [r.name for r in rows if r.active or not active_only]


def set_team(names):
    """Make exactly these names the active sales users (others are kept but deactivated)."""
    names = [n.strip() for n in names if n and n.strip()]
    with engine.begin() as c:
        existing = {r.name for r in c.execute(select(users.c.name))}
        for n in names:
            if n not in existing:
                c.execute(insert(users).values(name=n, active=True, added_on=now()))
        c.execute(update(users).values(active=users.c.name.in_(names)))


def next_owner(conn):
    """Auto-assign: the active user with the fewest leads in the last 24 hours (ties → alphabetical)."""
    names = [r.name for r in conn.execute(select(users.c.name).where(users.c.active == True)).all()]  # noqa: E712
    if not names:
        return None
    since = now() - pd.Timedelta(hours=24)
    counts = dict(conn.execute(select(leads.c.owner, func.count()).where(leads.c.created_on >= since)
                               .group_by(leads.c.owner)).all())
    return min(sorted(names), key=lambda n: counts.get(n, 0))


# ------------------------------------------------------------------ intake
FIELD_ALIASES = {
    "name": ["name", "full_name", "fullname", "first_name", "your_name"],
    "email": ["email", "email_address", "emailaddress", "work_email"],
    "phone": ["phone", "phone_number", "mobile", "mobile_number", "contact_number", "whatsapp"],
    "city": ["city", "location", "town"],
    "source": ["source", "utm_source", "lead_source", "platform"],
    "campaign": ["campaign", "utm_campaign", "campaign_name"],
    "medium": ["medium", "utm_medium"],
    "ad_name": ["ad_name", "utm_content", "ad"],
    "form_name": ["form_name", "form"],
    "message": ["message", "comments", "requirement", "interest", "notes"],
    "external_id": ["external_id", "leadgen_id", "lead_id", "id"],
}
# "fb"/"ig" are what Meta lead forms report as platform; the rest are common utm_source values
SOURCE_NAMES = {"fb": "Facebook Lead Ads", "ig": "Instagram Lead Ads", "facebook": "Facebook Ads",
                "instagram": "Instagram Ads", "google": "Google Ads", "whatsapp": "WhatsApp",
                "linkedin": "LinkedIn Ads", "website": "Website"}


def clean_payload(payload: dict) -> dict:
    low = {str(k).strip().lower().replace(" ", "_"): v for k, v in payload.items()}
    out = {}
    for field, keys in FIELD_ALIASES.items():
        for k in keys:
            v = low.get(k)
            if v not in (None, ""):
                out[field] = str(v).strip()[:1000]
                break
    if "name" not in out and (low.get("first_name") or low.get("last_name")):
        out["name"] = f"{low.get('first_name', '')} {low.get('last_name', '')}".strip()
    src = out.get("source", "")
    out["source"] = SOURCE_NAMES.get(src.lower(), src) or "Website"
    if out.get("email"):
        out["email"] = out["email"].lower()
    if out.get("phone"):
        out["phone"] = "".join(ch for ch in out["phone"] if ch.isdigit() or ch == "+")
    return out


def capture_lead(payload: dict, default_source=None, created_on=None):
    """Create a lead, or log a re-enquiry if the same email/phone already exists.
    Returns (lead_id, status) where status is 'created' | 'duplicate' | 'invalid'."""
    d = clean_payload(payload)
    if default_source and (not payload.get("source") and not payload.get("utm_source")):
        d["source"] = default_source
    if not d.get("email") and not d.get("phone"):
        return None, "invalid"
    with engine.begin() as c:
        if d.get("external_id"):
            row = c.execute(select(leads.c.id).where(leads.c.external_id == d["external_id"])).first()
            if row:
                return row.id, "duplicate"
        conds = []
        if d.get("email"):
            conds.append(leads.c.email == d["email"])
        if d.get("phone") and len(d["phone"]) >= 7:
            conds.append(leads.c.phone == d["phone"])
        row = c.execute(select(leads.c.id).where(or_(*conds))).first() if conds else None
        if row:
            c.execute(update(leads).where(leads.c.id == row.id).values(modified_on=now()))
            _event(c, row.id, "re-enquiry", json.dumps({k: d.get(k) for k in ("source", "campaign", "message")}))
            return row.id, "duplicate"
        lid = str(uuid.uuid4())
        owner = next_owner(c)
        t = created_on or now()
        c.execute(insert(leads).values(
            id=lid, name=d.get("name") or "(no name)", email=d.get("email"), phone=d.get("phone"),
            city=d.get("city"), source=d.get("source"), campaign=d.get("campaign"), medium=d.get("medium"),
            ad_name=d.get("ad_name"), form_name=d.get("form_name"), message=d.get("message"),
            stage="New", owner=owner, revenue=0.0, external_id=d.get("external_id"),
            created_on=t, modified_on=t, raw=json.dumps(payload, default=str)[:20000]))
        _event(c, lid, "created", f"via {d.get('source')}; assigned to {owner or 'nobody'}")
    return lid, "created"


# ------------------------------------------------------------------ work on leads
def update_leads(changes, by="app"):
    """changes: list of {id, owner?, stage?, revenue?}. Logs each change as an event."""
    n = 0
    with engine.begin() as c:
        for ch in changes:
            cur = c.execute(select(leads.c.owner, leads.c.stage, leads.c.revenue)
                            .where(leads.c.id == ch["id"])).first()
            if not cur:
                continue
            vals = {k: ch[k] for k in ("owner", "stage", "revenue") if k in ch and ch[k] != getattr(cur, k)}
            if not vals:
                continue
            vals["modified_on"] = now()
            c.execute(update(leads).where(leads.c.id == ch["id"]).values(**vals))
            for k, v in vals.items():
                if k != "modified_on":
                    _event(c, ch["id"], f"{k} changed", f"{getattr(cur, k)} → {v}", by)
            n += 1
    return n


def read_leads(tz_offset_hours=5.5):
    """All leads as the app's standard DataFrame."""
    from data import finish
    with engine.connect() as c:
        df = pd.read_sql(select(leads.c.id.label("lead_id"), leads.c.name, leads.c.email, leads.c.phone,
                                leads.c.source, leads.c.campaign, leads.c.stage, leads.c.owner,
                                leads.c.city, leads.c.revenue, leads.c.created_on, leads.c.modified_on), c)
    df["owner"] = df["owner"].fillna("Unassigned")
    return finish(df, tz_offset_hours)


def lead_events(lead_id):
    with engine.connect() as c:
        return pd.read_sql(select(events.c.at, events.c.by, events.c.kind, events.c.detail)
                           .where(events.c.lead_id == lead_id).order_by(events.c.at.desc()), c)


def load_sample(n=600, days=60):
    """Fill an empty database with sample leads so the app can be demoed."""
    from data import sample_data
    df = sample_data(days=days, n=n, seed=11)
    stage_map = {"Prospect": "New"}
    set_team(sorted(df["owner"].unique()) + team())
    with engine.begin() as c:
        for r in df.itertuples():
            lid = str(uuid.uuid4())
            created = (r.created_on - pd.Timedelta(hours=5.5)).to_pydatetime()
            c.execute(insert(leads).values(
                id=lid, name=r.name, email=f"sample{uuid.uuid4().hex[:8]}@example.com", phone=r.phone,
                city=r.city, source=r.source, campaign=r.campaign, stage=stage_map.get(r.stage, r.stage),
                owner=r.owner, revenue=float(r.revenue), external_id=f"sample-{lid}",
                created_on=created, modified_on=(r.modified_on - pd.Timedelta(hours=5.5)).to_pydatetime(),
                raw='{"sample": true}'))
    return len(df)


def clear_sample():
    with engine.begin() as c:
        ids = [r.id for r in c.execute(select(leads.c.id).where(leads.c.external_id.like("sample-%")))]
        c.execute(leads.delete().where(leads.c.external_id.like("sample-%")))
        if ids:
            c.execute(events.delete().where(events.c.lead_id.in_(ids)))
    return len(ids)
