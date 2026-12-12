import streamlit as st

from nlq import describe_scope, parse, run

ss = st.session_state
df_all = ss.get("df_all")

st.title("Ask the bot")
st.caption("Ask for any report in plain words. Name a sales user, source, campaign or period, "
           "and say chart, pie, line, table or just ask for a number.")

if df_all is None or df_all.empty:
    st.info("Load leads first: fetch from LeadSquared in the sidebar, or switch to Sample data.")
    st.stop()

cur = ss.get("cur", "₹")
d_from, d_to = ss["range"]
day = df_all["created_on"].dt.date
df_range = df_all[(day >= d_from) & (day <= d_to)]
engine = "Claude" if ss.get("api_key") else "built-in parser"
st.caption(f"Answers use leads created {d_from:%d %b} – {d_to:%d %b %Y} unless you name another period · "
           f"understanding questions with: {engine}")

EXAMPLES = [
    "Show sales user productivity",
    "Which campaign generates the most revenue?",
    "How many leads came in today?",
    "Leads per day as a line chart",
    "Top 3 sources by conversion rate as a pie",
    "How many leads did Aisha convert last month?",
    "Worst 3 users by contact rate",
    "List leads from WhatsApp",
]

ss.setdefault("chat", [])
cols = st.columns(4)
picked = None
for i, ex in enumerate(EXAMPLES):
    if cols[i % 4].button(ex, key=f"ex{i}", use_container_width=True):
        picked = ex


def show(msg, idx):
    res = msg["result"]
    st.markdown(res["text"])
    if res.get("fig") is not None:
        st.plotly_chart(res["fig"], use_container_width=True, key=f"fig{idx}")
    if res.get("table") is not None:
        t = res["table"]
        with st.expander("Report table", expanded=res.get("fig") is None or msg["spec"]["metric"] == "all"):
            st.dataframe(t, hide_index=True, use_container_width=True)
            st.download_button("Download CSV", t.to_csv(index=False).encode(), f"report_{idx}.csv",
                               "text/csv", key=f"dl{idx}")
    spec = msg["spec"]
    bits = [f"metric: {spec['metric']}"]
    if spec.get("group_by"):
        bits.append(f"by {spec['group_by']}")
    scope = describe_scope(spec)
    if scope:
        bits.append(scope.strip())
    st.caption("Read as → " + " · ".join(bits) + (f" · {spec['_note']}" if spec.get("_note") else ""))


for i, m in enumerate(ss["chat"]):
    with st.chat_message(m["role"]):
        if m["role"] == "user":
            st.markdown(m["text"])
        else:
            show(m, i)

question = st.chat_input("e.g. Show conversion rate by campaign for Google Ads this month") or picked
if question:
    ss["chat"].append({"role": "user", "text": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Building your report…"):
            spec, _ = parse(question, df_all, ss.get("api_key"), ss.get("model"))
            # no period named → use the dashboard's date range
            data = df_all if (spec.get("date_from") or spec.get("date_to")) else df_range
            result = run(spec, data, cur)
        msg = {"role": "assistant", "spec": spec, "result": result}
        show(msg, len(ss["chat"]))
    ss["chat"].append(msg)

if ss["chat"] and st.button("Clear chat"):
    ss["chat"] = []
    st.rerun()
