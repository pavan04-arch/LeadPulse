# LeadPulse: Lead Capture, Tracking & Analytics with an AI Bot

Admins, sales managers and operations managers often can't easily see how many leads are coming in, how productive each sales user is, or which campaigns bring revenue.
LeadPulse captures leads, assigns them to the team, and answers those questions on a live dashboard and through a chat bot.

**Where leads can come from**
- **Its own landing page** with a lead form that records the UTM source and campaign
- **Facebook and Instagram lead forms**, through Zapier / Make / n8n or a direct Meta webhook
- **Any website form or tool** that can send a webhook
- **A LeadSquared account**, through the Get Leads by Date Range API

**What the app does with them**
| Page | What it does |
|---|---|
| Dashboard | Leads coming in per day, leads by source, revenue and conversion by campaign, sales user productivity, stage funnel, and change against the previous period |
| Ask the bot | Type a question like *"show sales user productivity"* or *"which campaign generates the most revenue?"* and get a chart, a table or a one-line answer |
| Leads | Every lead, with auto-assignment, stage and revenue updates, overdue follow-up alerts, lead history, and leads added by hand |
| Team & lead sources | Add sales users, get the URLs to connect forms and Meta, send a test lead, load sample data |

---

## Run it on your computer

You need Python 3.10 or newer ([python.org/downloads](https://www.python.org/downloads/)). On Windows, tick **"Add Python to PATH"** during install.

```bash
cd leadpulse
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Mac / Linux
pip install -r requirements.txt
python run.py
```

- Landing page and lead intake API: http://localhost:8000
- Dashboard, bot and Leads page: http://localhost:8501

**First steps**
1. Open **Team & lead sources**, enter your sales users (one per line) and click **Save team**.
2. Open http://localhost:8000/?utm_source=facebook&utm_campaign=Test and submit the form.
3. Open **Leads**: the lead is there, already assigned to a sales user.
4. To demo with more data, click **Load 600 sample leads**. **Remove sample leads** deletes them again.

## How leads are handled

- **Auto-assignment:** each new lead goes to the active sales user with the fewest leads in the last 24 hours.
- **No duplicates:** if the phone number or email already exists, the app logs a *re-enquiry* on the existing lead and doesn't create a new one. Meta leads are matched by their lead ID.
- **Lead history:** every assignment, stage change and revenue update is logged with who did it and when.
- **Follow-up alerts:** leads still in *New* more than 2 hours after they came in are flagged on the Leads page.
- **Spam protection:** the landing form has a hidden honeypot field to catch bots.
- **Stages:** New, Contacted, Qualified, Negotiation, Customer, Not Interested. *Customer* counts as converted, and the revenue entered on it feeds the campaign revenue reports.

## Connect Facebook / Instagram lead forms

**Option A: Zapier / Make / n8n (quickest, no Meta app review)**
1. Trigger: **Facebook Lead Ads → New Lead**, then pick your Page and form.
2. Action: **Webhooks → POST** to `https://YOUR-SERVER/api/leads`, payload type JSON.
3. Map these fields: `full_name`, `email`, `phone_number`, `city`, `platform`, `campaign_name`, `ad_name`, `leadgen_id`.

`platform` comes through as `fb` or `ig`, so leads appear as *Facebook Lead Ads* or *Instagram Lead Ads*.

**Option B: Direct Meta webhook**
1. Create a Meta app and add **Webhooks → Page → leadgen**.
2. Use `https://YOUR-SERVER/api/meta-webhook` as the callback URL, with the verify token from `.env`.
3. Install the app on your Page.
4. In `.env`, set `META_PAGE_TOKEN` (a Page token with `leads_retrieval`) and `META_APP_SECRET` (the app uses it to check Meta's signature).
5. Meta only gives real leads to apps that passed App Review for `leads_retrieval` and `pages_manage_ads`. Before that, test with the Lead Ads Testing Tool, using an account that has a role on your app.

Meta needs a public HTTPS address. On your own computer, use a tunnel such as ngrok.

## Any other form or tool

```bash
curl -X POST http://localhost:8000/api/leads -H "Content-Type: application/json" \
  -d '{"name":"Ravi Kumar","phone":"+919876543210","utm_source":"google","utm_campaign":"Search Brand","city":"Hyderabad"}'
```

The endpoint also accepts normal HTML form posts. API docs are at `/api/docs`.

## Use with a LeadSquared account

In the sidebar, choose **My LeadSquared account** and enter the API host, access key and secret key (Settings → API and Webhooks). Then click **Fetch leads**. Field names can be changed under **Field mapping**.

## The bot

- **Without an API key** it uses a built-in parser. This parser understands sales users, sources, campaigns, stages and cities by name; metrics (leads, contacted, converted, conversion rate, revenue, productivity); groupings (by user, source, campaign, stage, city, day, week, month); periods (today, this week, last month, last 30 days); "top 5" or "worst 3"; and bar, line, pie, table or plain-number answers.
- **With a Claude API key** in the sidebar or `.env`, it understands free-form questions. Claude only turns the question into a small report spec, and the numbers are calculated from your own data. Claude never sees the lead list.

## Putting it online

The app runs as two services that share one database.

1. Create a **Postgres** database on Render, Railway, Neon or Supabase, and copy its URL.
2. **Intake service** (landing page + API): start command `uvicorn api:app --host 0.0.0.0 --port $PORT`.
3. **Dashboard service:** start command `streamlit run app.py --server.port $PORT --server.address 0.0.0.0`.
4. On both services, set `DATABASE_URL` and the other values from `.env.example`. Set `PUBLIC_API_URL` to the intake service's address.

Before real customers use it, add a login to the dashboard: it has none yet, so anyone with the link can see the leads.

## Files

| File | What it does |
|---|---|
| `run.py` | Starts the intake server and the dashboard together |
| `api.py` | Landing page, `/api/leads` webhook, Meta webhook |
| `landing/index.html` | Landing page with lead form (demo brand "Horizon Homes"; edit freely) |
| `db.py` | Lead database, auto-assignment, duplicate check, history |
| `app.py` | Sidebar settings and page navigation |
| `views/` | Dashboard, Ask the bot, Leads, Team & lead sources |
| `nlq.py` | Question → report spec → chart, table or text |
| `data.py` | Metric calculations and sample data |
| `lsq_client.py` | LeadSquared API client |

Keep `.env` private: it holds your keys and is already listed in `.gitignore`.
