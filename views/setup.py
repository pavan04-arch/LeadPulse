import json
import os

import streamlit as st

import db

ss = st.session_state
st.title("Team & lead sources")

base = os.getenv("PUBLIC_API_URL", "http://localhost:8000").rstrip("/")

# ------------------------------------------------------------------ team
st.subheader("1. Your sales team")
st.caption("New leads are auto-assigned to the active user with the fewest leads in the last 24 hours.")
names = st.text_area("One sales user per line", "\n".join(db.team()), height=150,
                     placeholder="Aisha Khan\nRahul Mehta\nPriya Nair")
if st.button("Save team", type="primary"):
    db.set_team(names.splitlines())
    st.success(f"Saved {len(db.team())} active sales users.")

# ------------------------------------------------------------------ sources
st.subheader("2. Connect where leads come from")
t1, t2, t3, t4 = st.tabs(["Landing page", "Meta / Instagram via Zapier or Make", "Meta direct webhook", "Any other form"])

with t1:
    st.markdown(f"Your landing page is live at **{base}/**. Every form submission lands here as a new lead, "
                "auto-assigned to a sales user.")
    st.markdown("Add UTM tags to the links in your ads, so each lead shows its source and campaign:")
    st.code(f"{base}/?utm_source=google&utm_campaign=Winter_Offer&utm_medium=cpc", language=None)
    st.caption("Edit landing/index.html to change the brand, text and form fields.")

with t2:
    st.markdown(
        "The quickest way to get Facebook and Instagram lead-form leads in, with no Meta app review:\n\n"
        "1. In **Zapier** (or **Make** / **n8n**), create a flow with trigger **Facebook Lead Ads → New Lead** and "
        "connect your Page and form.\n"
        "2. Add the action **Webhooks → POST**, with this URL:")
    st.code(f"{base}/api/leads", language=None)
    st.markdown("3. Payload type **JSON**. Map these fields (names are flexible, `full_name` and `phone_number` work too):")
    st.code(json.dumps({"full_name": "{{Full Name}}", "email": "{{Email}}", "phone_number": "{{Phone Number}}",
                        "city": "{{City}}", "platform": "{{Platform}}", "campaign_name": "{{Campaign Name}}",
                        "ad_name": "{{Ad Name}}", "leadgen_id": "{{Lead ID}}"}, indent=2), language="json")
    st.caption("platform comes through as fb or ig, so leads show as Facebook Lead Ads or Instagram Lead Ads. "
               "leadgen_id stops the same lead being added twice.")

with t3:
    st.markdown(
        "For a direct connection without Zapier, set up your own Meta app:\n\n"
        "1. At developers.facebook.com, create an app and add **Webhooks** → **Page** → subscribe to **leadgen**.\n"
        "2. Callback URL and verify token:")
    st.code(f"{base}/api/meta-webhook", language=None)
    st.markdown("Verify token: make up a long random text, put it in `.env` as `META_VERIFY_TOKEN`, "
                "and enter the same text in Meta.")
    st.markdown(
        "3. Install the app on your Page (subscribed_apps with `subscribed_fields=leadgen`).\n"
        "4. Put a Page access token with the `leads_retrieval` permission in `.env` as `META_PAGE_TOKEN`, "
        "and your app secret as `META_APP_SECRET`.\n\n"
        "Meta only gives real leads to apps that passed **App Review** for `leads_retrieval` and `pages_manage_ads`. "
        "Before that, test with the **Lead Ads Testing Tool**, using an account that has a role on your app.")
    st.caption("Your server needs a public HTTPS address for Meta to reach it. Locally, use a tunnel such as ngrok.")

with t4:
    st.markdown("Any website form, chatbot or tool can send a lead with a POST request:")
    st.code(f"""curl -X POST {base}/api/leads \\
  -H "Content-Type: application/json" \\
  -d '{{"name":"Ravi Kumar","phone":"+919876543210","email":"ravi@example.com","utm_source":"google","utm_campaign":"Search Brand","city":"Hyderabad"}}'""",
            language="bash")
    st.caption("Accepted fields: name, phone, email, city, source/utm_source, campaign/utm_campaign, utm_medium, "
               "utm_content, message. A lead needs at least a phone number or an email. If the phone or email "
               "already exists, it is logged as a re-enquiry, not a duplicate lead.")

# ------------------------------------------------------------------ test + sample
st.subheader("3. Test it")
a, b, c = st.columns(3)
if a.button("Send a test lead", use_container_width=True):
    import random
    n = random.randint(1000, 9999)
    lid, status = db.capture_lead({"name": f"Test Lead {n}", "phone": f"+91900000{n}",
                                   "utm_source": "website", "utm_campaign": "Test"})
    st.success(f"Test lead {status}. Open **Leads** to see it.")
if b.button("Load 600 sample leads", use_container_width=True):
    st.success(f"Loaded {db.load_sample()} sample leads (made-up data for demos).")
if c.button("Remove sample leads", use_container_width=True):
    st.success(f"Removed {db.clear_sample()} sample leads.")
