"""Lead intake server.

  GET  /                    landing page with the lead form
  POST /api/leads           new lead from the landing page, Zapier, Make, n8n or any webhook
  GET  /api/meta-webhook    Meta webhook verification
  POST /api/meta-webhook    Meta lead ads "leadgen" notifications (Facebook + Instagram lead forms)
  GET  /api/health          health check

Run:  uvicorn api:app --port 8000   (or python run.py to start this and the dashboard together)
"""
import hashlib
import hmac
import json
import os
from datetime import datetime
from pathlib import Path

import requests
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

import db

META_VERIFY_TOKEN = os.getenv("META_VERIFY_TOKEN", "")  # Meta verification is refused until you set one
META_APP_SECRET = os.getenv("META_APP_SECRET", "")
META_PAGE_TOKEN = os.getenv("META_PAGE_TOKEN", "")
META_GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v25.0")
HERE = Path(__file__).parent

app = FastAPI(title="LeadPulse intake", docs_url="/api/docs")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["POST", "GET"], allow_headers=["*"])


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/")
def landing():
    return FileResponse(HERE / "landing" / "index.html")


async def _payload(request: Request) -> dict:
    ctype = request.headers.get("content-type", "")
    if "application/json" in ctype:
        body = await request.json()
        if isinstance(body, list):
            body = body[0] if body else {}
        return body if isinstance(body, dict) else {}
    form = await request.form()
    return dict(form)


@app.post("/api/leads")
async def new_lead(request: Request):
    payload = await _payload(request)
    if payload.pop("company_website", ""):  # honeypot field: bots fill it, people never see it
        return {"ok": True, "status": "ignored"}
    lead_id, status = db.capture_lead(payload)
    if status == "invalid":
        return JSONResponse({"ok": False, "error": "Send at least an email or a phone number."}, 422)
    return {"ok": True, "status": status, "lead_id": lead_id}


# ------------------------------------------------------------------ Meta lead ads
@app.get("/api/meta-webhook")
def meta_verify(request: Request):
    q = request.query_params
    if META_VERIFY_TOKEN and q.get("hub.mode") == "subscribe" and q.get("hub.verify_token") == META_VERIFY_TOKEN:
        return PlainTextResponse(q.get("hub.challenge", ""))
    raise HTTPException(403, "Verification failed")


def fetch_meta_lead(leadgen_id):
    """Read a lead from the Graph API. Needs a Page access token with leads_retrieval."""
    base = f"https://graph.facebook.com/{META_GRAPH_VERSION}/{leadgen_id}"
    for fields in ("field_data,created_time,campaign_name,ad_name,form_id,platform", "field_data,created_time,form_id"):
        r = requests.get(base, params={"access_token": META_PAGE_TOKEN, "fields": fields}, timeout=20)
        if r.status_code == 200:
            return r.json()
    raise RuntimeError(f"Meta API {r.status_code}: {r.text[:300]}")


def meta_lead_to_payload(lead: dict, value: dict) -> dict:
    p = {f.get("name"): (f.get("values") or [""])[0] for f in lead.get("field_data", [])}
    p.update({
        "leadgen_id": lead.get("id") or value.get("leadgen_id"),
        "platform": lead.get("platform") or "fb",
        "campaign_name": lead.get("campaign_name") or "",
        "ad_name": lead.get("ad_name") or "",
        "form_name": f"Meta form {lead.get('form_id') or value.get('form_id', '')}",
    })
    return p


@app.post("/api/meta-webhook")
async def meta_leadgen(request: Request, x_hub_signature_256: str = Header(default="")):
    body = await request.body()
    if META_APP_SECRET:
        expected = "sha256=" + hmac.new(META_APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, x_hub_signature_256 or ""):
            raise HTTPException(403, "Bad signature")
    data = json.loads(body or b"{}")
    results = []
    for entry in data.get("entry", []):
        for ch in entry.get("changes", []):
            if ch.get("field") != "leadgen":
                continue
            v = ch.get("value", {})
            try:
                lead = fetch_meta_lead(v["leadgen_id"]) if META_PAGE_TOKEN else {"id": v.get("leadgen_id")}
                payload = meta_lead_to_payload(lead, v)
                created = None
                if lead.get("created_time"):
                    created = datetime.strptime(lead["created_time"][:19], "%Y-%m-%dT%H:%M:%S")
                if not META_PAGE_TOKEN:
                    payload["message"] = "Lead details not fetched: set META_PAGE_TOKEN"
                    payload["phone"] = f"meta-{v.get('leadgen_id')}"  # placeholder so it is still recorded
                results.append(db.capture_lead(payload, created_on=created)[1])
            except Exception as e:  # keep answering 200 so Meta does not disable the webhook
                results.append(f"error: {e}")
    return {"ok": True, "results": results}
