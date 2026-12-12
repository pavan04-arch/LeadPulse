from datetime import timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from data import summarize
from nlq import PALETTE, fmt_money

ss = st.session_state
df_all = ss.get("df_all")
if df_all is None or df_all.empty:
    st.title("Dashboard")
    if ss.get("mode", "").startswith("My lead database"):
        st.info("No leads yet. Open **Team & lead sources** to add your team and connect your landing page "
                "or Meta forms, or load sample leads there.")
    else:
        st.info("Enter your LeadSquared API details in the sidebar and click **Fetch leads**, "
                "or switch to **Sample data** to try the app.")
    st.stop()

cur = ss.get("cur", "₹")
d_from, d_to = ss["range"]
span = (d_to - d_from).days + 1
day = df_all["created_on"].dt.date
df = df_all[(day >= d_from) & (day <= d_to)]
prev = df_all[(day >= d_from - timedelta(days=span)) & (day < d_from)]


def style(fig, h=340):
    fig.update_layout(height=h, margin=dict(l=10, r=20, t=40, b=10), title_font_size=15,
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                      legend=dict(orientation="h", y=-0.2))
    return fig


# ------------------------------------------------------------------ header
st.title("Lead & sales performance")
src = "Sample data: made-up leads for demo" if ss.get("raw_source") == "sample" else ss.get("raw_source")
st.caption(f"Leads created {d_from:%d %b %Y} – {d_to:%d %b %Y} · {src} · "
           f"updated {ss['fetched_at']:%d %b, %H:%M}")

if df.empty:
    st.warning("No leads were created in this date range. Pick a wider range in the sidebar.")
    st.stop()

s, p = summarize(df), summarize(prev) if len(prev) else None


def delta(k, pct=False):
    if p is None or (not pct and not p[k]):
        return None
    if pct:
        return f"{s[k] - p[k]:+.1f} pts"
    return f"{100 * (s[k] - p[k]) / p[k]:+.0f}%"


c = st.columns(5)
c[0].metric("Leads captured", f"{int(s.leads):,}", delta("leads"), help="vs the previous period of the same length")
c[1].metric("Contacted", f"{s.contact_rate:.1f}%", delta("contact_rate", True))
c[2].metric("Converted", f"{int(s.converted):,}", delta("converted"))
c[3].metric("Conversion rate", f"{s.conversion_rate:.1f}%", delta("conversion_rate", True))
c[4].metric("Revenue", fmt_money(s.revenue, cur), delta("revenue"))

# ------------------------------------------------------------------ lead tracking
st.subheader("Lead tracking")
l, r = st.columns([3, 2])
with l:
    daily = df.groupby("day").size().reindex(pd.date_range(d_from, d_to).date, fill_value=0)
    t = pd.DataFrame({"Day": daily.index, "Leads": daily.values})
    t["7-day average"] = t["Leads"].rolling(7, min_periods=1).mean().round(1)
    fig = go.Figure()
    fig.add_bar(x=t["Day"], y=t["Leads"], name="Leads per day", marker_color="#9DB4D3")
    fig.add_scatter(x=t["Day"], y=t["7-day average"], name="7-day average", line=dict(color=PALETTE[0], width=3))
    st.plotly_chart(style(fig.update_layout(title="New leads coming in")), use_container_width=True)
with r:
    by_src = summarize(df, "source").sort_values("leads")
    fig = px.bar(by_src, x="leads", y="source", orientation="h", text="leads", title="Leads by source",
                 color_discrete_sequence=[PALETTE[1]], labels={"leads": "Leads", "source": ""})
    fig.update_traces(textposition="outside", cliponaxis=False)
    st.plotly_chart(style(fig), use_container_width=True)

# ------------------------------------------------------------------ campaigns
st.subheader("Which campaigns bring revenue")
camp = summarize(df, "campaign").sort_values("revenue", ascending=False)
l, r = st.columns([3, 2])
with l:
    top = camp.head(10).iloc[::-1]
    fig = px.bar(top, x="revenue", y="campaign", orientation="h", title="Revenue by campaign (top 10)",
                 text=[fmt_money(v, cur) for v in top["revenue"]],
                 color_discrete_sequence=[PALETTE[2]], labels={"revenue": "Revenue", "campaign": ""})
    fig.update_traces(textposition="outside", cliponaxis=False)
    st.plotly_chart(style(fig, 380), use_container_width=True)
with r:
    st.markdown("**Campaign scorecard**")
    st.dataframe(
        camp[["campaign", "leads", "converted", "conversion_rate", "revenue"]],
        hide_index=True, use_container_width=True, height=340,
        column_config={
            "campaign": "Campaign", "leads": "Leads", "converted": "Won",
            "conversion_rate": st.column_config.ProgressColumn("Conv. %", format="%.1f%%", min_value=0,
                                                               max_value=float(max(camp["conversion_rate"].max(), 1))),
            "revenue": st.column_config.NumberColumn("Revenue", format=f"{cur}%,.0f"),
        })

# ------------------------------------------------------------------ productivity
st.subheader("Sales user productivity")
users = summarize(df, "owner").sort_values("converted", ascending=False)
l, r = st.columns([2, 3])
with l:
    u = users.sort_values("leads")
    fig = go.Figure()
    fig.add_bar(y=u["owner"], x=u["leads"] - u["converted"], name="Not converted", orientation="h",
                marker_color="#C9D6E8")
    fig.add_bar(y=u["owner"], x=u["converted"], name="Converted", orientation="h", marker_color=PALETTE[0])
    fig.update_layout(barmode="stack", title="Leads handled and converted")
    st.plotly_chart(style(fig, 40 * len(u) + 140), use_container_width=True)
with r:
    st.dataframe(
        users[["owner", "leads", "contacted", "contact_rate", "converted", "conversion_rate", "revenue"]],
        hide_index=True, use_container_width=True,
        column_config={
            "owner": "Sales user", "leads": "Leads", "contacted": "Contacted",
            "contact_rate": st.column_config.NumberColumn("Contact %", format="%.1f%%"),
            "converted": "Converted",
            "conversion_rate": st.column_config.ProgressColumn("Conv. %", format="%.1f%%", min_value=0,
                                                               max_value=float(max(users["conversion_rate"].max(), 1))),
            "revenue": st.column_config.NumberColumn("Revenue", format=f"{cur}%,.0f"),
        })
    # only call out people once they have enough leads for the numbers to mean something
    enough = users[users["leads"] >= max(5, users["leads"].median() / 2)]
    if len(enough) >= 2:
        best = enough.iloc[0]
        slow = enough.sort_values("contact_rate").iloc[0]
        st.caption(f"Top performer: **{best.owner}** ({int(best.converted)} converted, {best.conversion_rate:.1f}%). "
                   f"Needs attention: **{slow.owner}** has contacted only {slow.contact_rate:.0f}% of their leads.")
    else:
        st.caption("Top performer and follow-up alerts appear once sales users have at least 5 leads each.")
    st.download_button("Download productivity report (CSV)", users.to_csv(index=False).encode(),
                       f"sales_user_productivity_{d_from}_{d_to}.csv", "text/csv")

# ------------------------------------------------------------------ funnel
st.subheader("Lead stage funnel")
stages = summarize(df, "stage").sort_values("leads", ascending=False)
fig = px.funnel(stages, x="leads", y="stage", color_discrete_sequence=[PALETTE[1]],
                labels={"leads": "Leads", "stage": ""})
st.plotly_chart(style(fig, 60 * len(stages) + 60), use_container_width=True)

# ------------------------------------------------------------------ latest leads
with st.expander(f"Latest leads ({len(df):,})"):
    q = st.text_input("Search by name, user, source or campaign")
    show = df.sort_values("created_on", ascending=False)
    if q:
        m = show[["name", "owner", "source", "campaign", "stage", "city"]].apply(
            lambda col: col.astype(str).str.contains(q, case=False)).any(axis=1)
        show = show[m]
    st.dataframe(show[["name", "owner", "source", "campaign", "stage", "city", "revenue", "created_on"]].head(500),
                 hide_index=True, use_container_width=True,
                 column_config={"name": "Lead", "owner": "Sales user", "source": "Source", "campaign": "Campaign",
                                "stage": "Stage", "city": "City",
                                "revenue": st.column_config.NumberColumn("Revenue", format=f"{cur}%,.0f"),
                                "created_on": st.column_config.DatetimeColumn("Created", format="DD MMM YYYY, HH:mm")})
