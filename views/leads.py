from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

import db

ss = st.session_state
st.title("Leads")
raw = ss.get("raw")
if raw is None or raw.empty:
    st.info("No leads yet. Open **Team & lead sources** to add your sales team and connect your forms, "
            "or load sample leads there to try the app.")
    st.stop()

team = db.team()
cur = ss.get("cur", "₹")

# ------------------------------------------------------------------ filters
c = st.columns([1.2, 1, 1, 1.4])
viewer = c[0].selectbox("View as", ["Manager (all leads)"] + team,
                        help="Sales users see only their own leads.")
stage_f = c[1].multiselect("Stage", db.STAGES)
source_f = c[2].multiselect("Source", sorted(raw["source"].unique()))
search = c[3].text_input("Search name, phone, email or campaign")

df = raw.sort_values("created_on", ascending=False)
if viewer != "Manager (all leads)":
    df = df[df["owner"] == viewer]
if stage_f:
    df = df[df["stage"].isin(stage_f)]
if source_f:
    df = df[df["source"].isin(source_f)]
if search:
    m = df[["name", "phone", "email", "campaign"]].astype(str).apply(
        lambda col: col.str.contains(search, case=False, regex=False)).any(axis=1)
    df = df[m]

# ------------------------------------------------------------------ follow-up alerts
now_local = datetime.utcnow() + timedelta(hours=float(ss.get("tz", 5.5)))
mine = raw if viewer == "Manager (all leads)" else raw[raw["owner"] == viewer]
new = mine[mine["stage"] == "New"]
overdue = new[new["created_on"] < now_local - timedelta(hours=2)]
k = st.columns(4)
k[0].metric("Leads shown", f"{len(df):,}")
k[1].metric("Not yet contacted", f"{len(new):,}")
k[2].metric("Waiting over 2 hours", f"{len(overdue):,}",
            help="Leads still in 'New' more than 2 hours after they came in")
k[3].metric("Unassigned", f"{int((mine['owner'] == 'Unassigned').sum()):,}")
if len(overdue) and viewer == "Manager (all leads)":
    who = overdue["owner"].value_counts().head(3)
    st.warning("Follow-up overdue: " + ", ".join(f"{o} ({n})" for o, n in who.items()))

# ------------------------------------------------------------------ editable table
st.caption("Change **Sales user**, **Stage** or **Revenue** in the table, then click **Save changes**.")
cols = ["lead_id", "name", "owner", "stage", "revenue", "phone", "email", "source", "campaign", "city", "created_on"]
view = df[cols].head(1000).reset_index(drop=True)
edited = st.data_editor(
    view, hide_index=True, use_container_width=True, height=480, key="lead_editor",
    disabled=["lead_id", "name", "phone", "email", "source", "campaign", "city", "created_on"],
    column_config={
        "lead_id": None,
        "name": "Lead", "phone": "Phone", "email": "Email", "source": "Source", "campaign": "Campaign",
        "city": "City",
        "created_on": st.column_config.DatetimeColumn("Came in", format="DD MMM, HH:mm"),
        "owner": st.column_config.SelectboxColumn("Sales user", options=team + ["Unassigned"], required=True),
        "stage": st.column_config.SelectboxColumn("Stage", options=db.STAGES, required=True),
        "revenue": st.column_config.NumberColumn("Revenue", min_value=0, step=1000, format=f"{cur}%,.0f"),
    })

changes = []
for (_, a), (_, b) in zip(view.iterrows(), edited.iterrows()):
    ch = {"id": a.lead_id}
    if a.owner != b.owner:
        ch["owner"] = None if b.owner == "Unassigned" else b.owner
    if a.stage != b.stage:
        ch["stage"] = b.stage
    if float(a.revenue) != float(b.revenue or 0):
        ch["revenue"] = float(b.revenue or 0)
    if len(ch) > 1:
        changes.append(ch)

l, r = st.columns([1, 3])
if l.button(f"Save changes ({len(changes)})", type="primary", disabled=not changes, use_container_width=True):
    who = "manager" if viewer == "Manager (all leads)" else viewer
    n = db.update_leads(changes, by=who)
    st.toast(f"Saved {n} lead(s).")
    del ss["lead_editor"]
    st.rerun()
if any(c.get("stage") == "Customer" and not c.get("revenue") for c in changes):
    r.info("Tip: add the deal value in Revenue when a lead becomes a Customer, so campaign revenue is tracked.")

# ------------------------------------------------------------------ history + manual add
l, r = st.columns(2)
with l.expander("Lead history"):
    if len(df):
        pick = st.selectbox("Lead", df["lead_id"].head(300),
                            format_func=lambda i: f"{raw.loc[raw.lead_id == i, 'name'].iloc[0]} · "
                                                  f"{raw.loc[raw.lead_id == i, 'phone'].iloc[0] or ''}")
        h = db.lead_events(pick)
        if len(h):
            h["at"] = pd.to_datetime(h["at"]) + pd.Timedelta(hours=float(ss.get("tz", 5.5)))
        st.dataframe(h, hide_index=True, use_container_width=True,
                     column_config={"at": st.column_config.DatetimeColumn("When", format="DD MMM, HH:mm"),
                                    "by": "By", "kind": "What", "detail": "Detail"})
with r.expander("Add a lead by hand (walk-in, phone call)"):
    with st.form("add", clear_on_submit=True):
        name = st.text_input("Name")
        a, b = st.columns(2)
        phone, email = a.text_input("Phone"), b.text_input("Email")
        a, b = st.columns(2)
        source = a.selectbox("Source", ["Walk-in", "Phone call", "Referral", "Event", "Other"])
        city = b.text_input("City")
        if st.form_submit_button("Add lead"):
            lid, status = db.capture_lead({"name": name, "phone": phone, "email": email,
                                           "source": source, "city": city, "campaign": source})
            if status == "invalid":
                st.error("Enter a phone number or email.")
            elif status == "duplicate":
                st.warning("This person is already a lead. Logged it as a re-enquiry.")
            else:
                st.success("Lead added and assigned.")
                st.rerun()
