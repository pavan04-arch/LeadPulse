"""Turns a plain-English question into a report spec, then runs it on the leads table.

The spec is a small JSON object, so the bot never runs generated code:
{
  "metric": "leads|contacted|converted|conversion_rate|contact_rate|revenue|all",
  "group_by": "owner|source|campaign|stage|city|day|week|month|null",
  "filters": {"owner": [...], "source": [...], "campaign": [...], "stage": [...], "city": [...]},
  "date_from": "YYYY-MM-DD|null", "date_to": "YYYY-MM-DD|null",
  "output": "auto|bar|line|pie|table|text",
  "top_n": int|null,
  "title": "short report title"
}
"""
import json
import re
from datetime import date, timedelta

import pandas as pd
import plotly.express as px

from data import DIMENSIONS, METRICS, summarize

PALETTE = ["#1F3864", "#2E86AB", "#F18F01", "#3BB273", "#C73E1D", "#7B5EA7", "#8C8C8C", "#E2B13C"]


# ------------------------------------------------------------- rule-based parser
GROUP_WORDS = [
    ("owner", r"\b(sales ?users?|users?|owners?|agents?|reps?|executives?|counsell?ors?|team members?|productivity|performance|leaderboard|who)\b"),
    ("campaign", r"\bcampaigns?\b"),
    ("source", r"\b(sources?|channels?)\b"),
    ("stage", r"\b(stages?|funnel|pipeline)\b"),
    ("city", r"\b(city|cities|locations?|regions?)\b"),
    ("month", r"\b(monthly|per month|by month|month on month|each month)\b"),
    ("week", r"\b(weekly|per week|by week|week on week|each week)\b"),
    ("day", r"\b(daily|per day|by day|day wise|trend|over time|each day)\b"),
]
METRIC_WORDS = [
    ("all", r"\b(productivity|performance|summary|scorecard|leaderboard)\b"),
    ("revenue", r"\b(revenue|sales value|amount|money|income|earning)\b"),
    ("conversion_rate", r"\b(conversion rate|conversion %|conversion percent|win rate|convert(ing)? best)\b"),
    ("contact_rate", r"\b(contact rate|contacted %|response rate)\b"),
    ("converted", r"\b(convert(s|ed)?|conversions?|won|customers?|closed|enrolled)\b"),
    ("contacted", r"\b(contacted|called|followed up|touched)\b"),
]


def _dates_from_text(t, today):
    m = re.search(r"last (\d+) (day|week|month)s?", t)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        days = n * {"day": 1, "week": 7, "month": 30}[unit]
        return today - timedelta(days=days - 1), today
    if "today" in t:
        return today, today
    if "yesterday" in t:
        return today - timedelta(days=1), today - timedelta(days=1)
    if "this week" in t:
        return today - timedelta(days=today.weekday()), today
    if "last week" in t:
        start = today - timedelta(days=today.weekday() + 7)
        return start, start + timedelta(days=6)
    if "this month" in t:
        return today.replace(day=1), today
    if "last month" in t:
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    return None, None


def rule_parse(question, df, today=None):
    t = question.lower()
    today = today or date.today()
    spec = {"metric": "leads", "group_by": None, "filters": {}, "date_from": None,
            "date_to": None, "output": "auto", "top_n": None, "title": question.strip()[:80]}

    # filters: any known value of a dimension named in the question
    for col in ["owner", "source", "campaign", "stage", "city"]:
        hits = []
        for v in sorted(df[col].dropna().unique(), key=len, reverse=True):
            vl = str(v).lower()
            if vl in ("(not set)",) or len(vl) < 3:
                continue
            first = vl.split()[0]
            if vl in t or (col == "owner" and len(first) > 3 and re.search(rf"\b{re.escape(first)}\b", t)):
                if not any(vl in h.lower() for h in hits):
                    hits.append(v)
        if hits:
            spec["filters"][col] = hits

    for key, pat in METRIC_WORDS:
        if re.search(pat, t):
            spec["metric"] = key
            break
    for key, pat in GROUP_WORDS:
        if re.search(pat, t):
            spec["group_by"] = key
            break
    # a single named user/source asked about -> don't group by that same thing
    g = spec["group_by"]
    if g and g in spec["filters"] and len(spec["filters"][g]) == 1 and spec["metric"] != "all":
        spec["group_by"] = None
    if spec["metric"] == "all" and not spec["group_by"]:
        spec["group_by"] = "owner"
    if spec["group_by"] is None and re.search(r"\b(by|per|wise|each|split|break ?down)\b", t):
        spec["group_by"] = "source"

    for kind in ["pie", "line", "table", "bar"]:
        if re.search(rf"\b{kind}\b", t):
            spec["output"] = kind
    if re.search(r"\b(list|show me the leads|details|export)\b", t) and spec["output"] == "auto":
        spec["output"] = "table"
    if re.search(r"\b(how many|total|count|what is|what's|tell me)\b", t) and spec["group_by"] is None:
        spec["output"] = "text"

    m = re.search(r"\b(top|best|bottom|worst) (\d+)\b", t)
    if m:
        spec["top_n"] = int(m.group(2)) * (-1 if m.group(1) in ("bottom", "worst") else 1)
    elif re.search(r"\b(best|top|highest|most)\b", t) and spec["group_by"]:
        spec["top_n"] = 5
    elif re.search(r"\b(worst|lowest|least)\b", t) and spec["group_by"]:
        spec["top_n"] = -5

    f, to = _dates_from_text(t, today)
    if f:
        spec["date_from"], spec["date_to"] = f.isoformat(), to.isoformat()
    return spec


# ------------------------------------------------------------- Claude parser
SYSTEM = """You turn a CRM user's question about their leads into a JSON report spec.
Reply with ONLY the JSON object, no prose. Schema:
{"metric": one of ["leads","contacted","converted","conversion_rate","contact_rate","revenue","all"],
 "group_by": one of ["owner","source","campaign","stage","city","day","week","month"] or null,
 "filters": {"owner": [...], "source": [...], "campaign": [...], "stage": [...], "city": [...]} (use only exact values from the lists given; omit keys not needed),
 "date_from": "YYYY-MM-DD" or null, "date_to": "YYYY-MM-DD" or null,
 "output": one of ["auto","bar","line","pie","table","text"],
 "top_n": integer (negative for bottom N) or null,
 "title": short report title}
Rules: "owner" means sales user. "all" = full productivity scorecard (leads, contacted, converted, rates, revenue).
Use "text" when the user asks a single number or yes/no style question. Use "line" for trends over time.
Leave dates null unless the user names a period; resolve relative periods against today's date."""


def claude_parse(question, df, api_key, model, today=None):
    import anthropic
    today = today or date.today()
    values = {c: sorted(map(str, df[c].dropna().unique()))[:60] for c in ["owner", "source", "campaign", "stage", "city"]}
    prompt = (f"Today is {today.isoformat()}.\nAvailable values: {json.dumps(values)}\n"
              f"Question: {question}")
    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(model=model, max_tokens=500, system=SYSTEM,
                                 messages=[{"role": "user", "content": prompt}])
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    m = re.search(r"\{.*\}", text, re.S)
    spec = json.loads(m.group(0))
    return clean_spec(spec, df)


def clean_spec(spec, df):
    out = {"metric": spec.get("metric") if spec.get("metric") in list(METRICS) + ["all"] else "leads",
           "group_by": spec.get("group_by") if spec.get("group_by") in DIMENSIONS else None,
           "filters": {}, "date_from": spec.get("date_from"), "date_to": spec.get("date_to"),
           "output": spec.get("output") if spec.get("output") in ["auto", "bar", "line", "pie", "table", "text"] else "auto",
           "top_n": spec.get("top_n") if isinstance(spec.get("top_n"), int) else None,
           "title": str(spec.get("title") or "Report")[:80]}
    for col, vals in (spec.get("filters") or {}).items():
        if col in ["owner", "source", "campaign", "stage", "city"] and vals:
            known = set(map(str, df[col].unique()))
            keep = [v for v in (vals if isinstance(vals, list) else [vals]) if str(v) in known]
            if keep:
                out["filters"][col] = keep
    return out


def parse(question, df, api_key=None, model=None):
    """Returns (spec, engine_name)."""
    if api_key:
        try:
            return claude_parse(question, df, api_key, model), "Claude"
        except Exception as e:  # fall back to the built-in parser
            spec = rule_parse(question, df)
            spec["_note"] = f"Claude was not reachable ({type(e).__name__}); used the built-in parser."
            return spec, "Built-in"
    return rule_parse(question, df), "Built-in"


# ------------------------------------------------------------- run a spec
def fmt_money(x, cur):
    if abs(x) >= 1e7 and cur == "₹":
        return f"{cur}{x/1e7:.2f} Cr"
    if abs(x) >= 1e5 and cur == "₹":
        return f"{cur}{x/1e5:.2f} L"
    if abs(x) >= 1e6:
        return f"{cur}{x/1e6:.2f}M"
    return f"{cur}{x:,.0f}"


def fmt_val(metric, v, cur):
    if metric == "revenue":
        return fmt_money(v, cur)
    if metric.endswith("rate"):
        return f"{v:.1f}%"
    return f"{int(v):,}"


def run(spec, df, cur="₹"):
    """Returns dict(text, table, fig, rows) for a spec."""
    d = df
    for col, vals in spec.get("filters", {}).items():
        d = d[d[col].isin(vals)]
    if spec.get("date_from"):
        d = d[d["created_on"].dt.date >= date.fromisoformat(spec["date_from"])]
    if spec.get("date_to"):
        d = d[d["created_on"].dt.date <= date.fromisoformat(spec["date_to"])]

    metric, g, out = spec["metric"], spec.get("group_by"), spec.get("output", "auto")
    scope = describe_scope(spec)
    if d.empty:
        return {"text": f"No leads match{scope or ' this question'}.", "table": None, "fig": None, "rows": 0}

    if out == "table" and g is None and metric in ("leads", "all"):
        t = d.sort_values("created_on", ascending=False)[
            ["name", "owner", "source", "campaign", "stage", "city", "revenue", "created_on"]].head(500)
        return {"text": f"{len(d):,} leads{scope}. Showing the latest {len(t)}.", "table": t, "fig": None, "rows": len(d)}

    if g is None:
        s = summarize(d)
        if metric == "all":
            text = (f"{scope.strip(' ,').capitalize() + ': ' if scope else ''}{int(s.leads):,} leads, "
                    f"{int(s.contacted):,} contacted ({s.contact_rate:.1f}%), {int(s.converted):,} converted "
                    f"({s.conversion_rate:.1f}%), revenue {fmt_money(s.revenue, cur)}.")
        else:
            text = f"**{METRICS[metric]}{scope}: {fmt_val(metric, s[metric], cur)}**"
            if metric in ("converted", "conversion_rate", "revenue"):
                text += f"  \n(from {int(s.leads):,} leads, {int(s.converted):,} converted)"
        return {"text": text, "table": None, "fig": None, "rows": len(d)}

    col, label = DIMENSIONS[g]
    t = summarize(d, col)
    sort_metric = "converted" if metric == "all" else metric
    time_axis = g in ("day", "week", "month")
    if time_axis:
        t = t.sort_values(col)
    else:
        t = t.sort_values(sort_metric, ascending=False)
        if spec.get("top_n"):
            n = spec["top_n"]
            t = t.head(n) if n > 0 else t.tail(-n).iloc[::-1]

    nice = t.rename(columns={col: label, **METRICS})
    if metric != "all":
        nice = nice[[label, METRICS[metric]] + ([METRICS["leads"]] if metric != "leads" else [])]

    # chart
    fig = None
    kind = out
    if kind in ("auto", "text"):
        kind = "line" if time_axis else ("table" if metric == "all" and out == "text" else "bar")
    y = METRICS[sort_metric]
    title = spec.get("title") or f"{y} by {label.lower()}"
    if kind == "line":
        fig = px.line(nice, x=label, y=y, markers=True, title=title, color_discrete_sequence=PALETTE)
    elif kind == "pie":
        fig = px.pie(nice, names=label, values=y, title=title, color_discrete_sequence=PALETTE, hole=0.45)
    elif kind == "bar":
        h = nice.iloc[::-1] if not time_axis else nice
        fig = px.bar(h, x=y, y=label, orientation="h", title=title, text=y,
                     color_discrete_sequence=PALETTE) if not time_axis else \
            px.bar(h, x=label, y=y, title=title, color_discrete_sequence=PALETTE)
        if not time_axis:
            fig.update_traces(texttemplate="%{text:,.0f}" if not y.endswith("%") else "%{text:.1f}%",
                              textposition="outside", cliponaxis=False)
            fig.update_layout(height=max(320, 34 * len(h) + 120))
    if fig is not None:
        fig.update_layout(margin=dict(l=10, r=30, t=50, b=10), title_font_size=16,
                          plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")

    # one-line takeaway
    if time_axis:
        top = t.loc[t[sort_metric].idxmax()]
        text = (f"{METRICS[sort_metric]} by {label.lower()}{scope}: peak of "
                f"{fmt_val(sort_metric, top[sort_metric], cur)} on {top[col]}.")
    else:
        top = t.iloc[0]
        total = summarize(d)
        bottom = (spec.get("top_n") or 0) < 0
        lead = (f"Lowest is **{top[col]}** with " if bottom else f"**{top[col]}** leads with ") + fmt_val(sort_metric, top[sort_metric], cur)
        if sort_metric in ("leads", "converted", "revenue") and total[sort_metric]:
            lead += f" ({100 * top[sort_metric] / total[sort_metric]:.0f}% of the total)"
        text = f"{METRICS[sort_metric]} by {label.lower()}{scope}. {lead}."
        if metric == "all":
            low = t.sort_values("conversion_rate").iloc[0]
            text += (f" Lowest conversion: {low[col]} at {low['conversion_rate']:.1f}% "
                     f"from {int(low['leads'])} leads.")
    return {"text": text, "table": nice, "fig": fig if kind != "table" else None, "rows": len(d)}


def describe_scope(spec):
    parts = []
    for col, vals in spec.get("filters", {}).items():
        parts.append(f"{DIMENSIONS[col][1].lower()} {', '.join(map(str, vals))}")
    if spec.get("date_from") or spec.get("date_to"):
        parts.append(f"{spec.get('date_from') or '…'} to {spec.get('date_to') or '…'}")
    return (" for " + "; ".join(parts)) if parts else ""
