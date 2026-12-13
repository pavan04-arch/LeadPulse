"""LeadPulse: CRM lead analytics for LeadSquared, with a dashboard and a chat bot.
Run:  streamlit run app.py
"""
import os
from datetime import date, datetime, time, timedelta

import streamlit as st

from data import add_flags, default_stage_groups, normalize, sample_data
from lsq_client import DEFAULT_FIELDS, LSQError, fetch_leads

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
st.set_page_config(page_title="LeadPulse · CRM Analytics", page_icon=os.path.join(HERE, "static", "icon.svg"),
                   layout="wide")
st.logo(os.path.join(HERE, "static", "logo.svg"), size="large", icon_image=os.path.join(HERE, "static", "icon.svg"))
st.markdown("""<style>
[data-testid="stMetric"]{background:#fff;border:1px solid #E2E8F0;border-radius:14px;padding:16px 18px;
  box-shadow:0 1px 2px rgba(15,23,42,.04),0 4px 14px rgba(15,23,42,.04)}
[data-testid="stMetricLabel"] p{color:#64748B;font-weight:500;font-size:.85rem}
[data-testid="stMetricValue"]{font-size:1.75rem;letter-spacing:-.02em}
[data-testid="stPlotlyChart"],[data-testid="stDataFrame"]{background:#fff;border:1px solid #E2E8F0;border-radius:14px;padding:6px}
.block-container{padding-top:2.2rem;max-width:1320px}
h1{letter-spacing:-.03em} h2,h3{letter-spacing:-.02em}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p{color:#94A3B8}
</style>""", unsafe_allow_html=True)

# one chart style for every page
import plotly.graph_objects as go
import plotly.io as pio
pio.templates["leadpulse"] = go.layout.Template(layout=dict(
    font=dict(family="Inter, sans-serif", color="#334155", size=12),
    title=dict(font=dict(family="Plus Jakarta Sans, Inter, sans-serif", size=15, color="#0F172A")),
    colorway=["#4F46E5", "#14B8A6", "#F59E0B", "#EC4899", "#0EA5E9", "#8B5CF6", "#64748B", "#22C55E"],
    xaxis=dict(gridcolor="#EEF2F7", linecolor="#E2E8F0", zeroline=False),
    yaxis=dict(gridcolor="#EEF2F7", linecolor="#E2E8F0", zeroline=False),
    hoverlabel=dict(bgcolor="#0F172A", font=dict(color="#fff", family="Inter")),
))
pio.templates.default = "plotly_white+leadpulse"


def env(name, default=""):
    try:
        return st.secrets.get(name, os.getenv(name, default))
    except Exception:
        return os.getenv(name, default)


ss = st.session_state

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.caption("Lead capture & sales analytics")

    MODES = ["My lead database (forms & Meta)", "My LeadSquared account", "Sample data (demo)"]
    demo = str(env("DEMO_MODE", "")).lower() in ("1", "true", "yes")
    if demo:  # public demo link: sample data only, nothing to log in to
        mode = MODES[2]
        st.info("Demo version with sample data (made-up leads).")
    else:
        mode = st.radio("Data", MODES, index=1 if env("LSQ_ACCESS_KEY") else 0,
                        help="Lead database: leads from your landing page and Meta/Instagram forms.")
    ss["mode"] = mode

    today = date.today()
    rng = st.date_input("Leads created between", (today - timedelta(days=29), today), max_value=today)
    rng = list(rng) if isinstance(rng, (list, tuple)) else [rng]
    d_from, d_to = rng[0], rng[-1]  # while picking, only the start date is set

    if mode == "My LeadSquared account":
        host = st.text_input("API host", env("LSQ_HOST", ""),
                             placeholder="api-xxxx.leadsquared.com",
                             help="Settings → API and Webhooks in LeadSquared shows your API host.")
        ak = st.text_input("Access key", env("LSQ_ACCESS_KEY"), type="password")
        sk = st.text_input("Secret key", env("LSQ_SECRET_KEY"), type="password")
        tz = st.number_input("Your time zone (hours from UTC)", value=float(env("LSQ_TZ_OFFSET", "5.5")), step=0.5)
        with st.expander("Field mapping"):
            st.caption("LeadSquared schema names for each field. Change them if your account uses custom fields.")
            fields = {k: st.text_input(k.replace("_", " ").capitalize(), v, key=f"f_{k}")
                      for k, v in DEFAULT_FIELDS.items()}
        if st.button("Fetch leads", type="primary", width="stretch"):
            if not (host and ak and sk):
                st.error("Enter the API host, access key and secret key.")
            else:
                # fetch the previous period too, so the dashboard can show change vs before
                span = (d_to - d_from).days + 1
                start_local = datetime.combine(d_from - timedelta(days=span), time.min)
                start_utc = start_local - timedelta(hours=tz)
                bar = st.progress(0.0, "Fetching leads…")
                try:
                    raw = fetch_leads(host, ak, sk, start_utc, datetime.utcnow(), fields,
                                      progress=lambda got, tot: bar.progress(min(got / tot, 1.0) if tot else 0.5,
                                                                             f"Fetched {got:,} leads"))
                    ss["raw"] = normalize(raw, fields, tz)
                    ss["raw_source"] = f"LeadSquared · {host}"
                    ss["fetched_at"] = datetime.now()
                    bar.empty()
                    st.success(f"Loaded {len(ss['raw']):,} leads.")
                except LSQError as e:
                    bar.empty()
                    st.error(str(e))
    elif mode == MODES[0]:
        import db
        tz = float(env("LSQ_TZ_OFFSET", "5.5"))
        ss["tz"] = tz
        ss["raw"] = db.read_leads(tz)  # re-read on every interaction so new leads show up
        ss["raw_source"] = "Lead database · landing page, Meta & webhooks"
        ss["fetched_at"] = datetime.now()
        st.button("Refresh", width="stretch")
    else:
        if ss.get("raw_source") != "sample":
            ss["raw"] = sample_data()
            ss["raw_source"] = "sample"
            ss["fetched_at"] = datetime.now()

    raw = ss.get("raw")
    if raw is not None and len(raw):
        stages = sorted(raw["stage"].unique())
        conv_def, fresh_def = default_stage_groups(stages)
        with st.expander("Stage settings"):
            conv = st.multiselect("Stages that count as converted", stages, conv_def)
            fresh = st.multiselect("Stages that mean not yet contacted", stages, fresh_def)
        ss["cur"] = st.text_input("Currency symbol", env("CURRENCY", "₹"))
        ss["df_all"] = add_flags(raw, conv, fresh)
        ss["range"] = (d_from, d_to)

    if demo:  # the demo never asks visitors for keys
        ss["api_key"], ss["model"] = env("ANTHROPIC_API_KEY"), env("CLAUDE_MODEL", "claude-sonnet-5-5")
    else:
        with st.expander("AI bot (optional)"):
            ss["api_key"] = st.text_input("Claude API key", env("ANTHROPIC_API_KEY"), type="password",
                                          help="With a key, the bot uses Claude to understand any question. "
                                               "Without one, it uses the built-in parser.")
            ss["model"] = st.text_input("Model", env("CLAUDE_MODEL", "claude-sonnet-5-5"))

pages = [
    st.Page("views/dashboard.py", title="Dashboard", icon=":material/space_dashboard:", default=True),
    st.Page("views/ask.py", title="Ask the bot", icon=":material/forum:"),
]
if mode == MODES[0]:
    pages.append(st.Page("views/leads.py", title="Leads", icon=":material/contacts:"))
    pages.append(st.Page("views/setup.py", title="Team & lead sources", icon=":material/tune:"))
pg = st.navigation(pages)
pg.run()
