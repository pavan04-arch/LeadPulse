"""LeadSquared API client: fetch leads with the 'Get Leads by Date Range' API
(POST /v2/LeadManagement.svc/Leads.RecentlyModified)."""
from datetime import datetime

import requests

# LeadSquared field (schema) names the app asks for. Change them in the sidebar
# if your account uses different custom fields.
DEFAULT_FIELDS = {
    "lead_id": "ProspectID",
    "first_name": "FirstName",
    "last_name": "LastName",
    "email": "EmailAddress",
    "phone": "Phone",
    "source": "Source",
    "campaign": "SourceCampaign",
    "stage": "ProspectStage",
    "owner": "OwnerIdName",
    "city": "mx_City",
    "revenue": "mx_Revenue",
    "created_on": "CreatedOn",
    "modified_on": "ModifiedOn",
}

PAGE_SIZE = 1000  # the API returns at most 5000 leads per call


class LSQError(Exception):
    pass


def fetch_leads(host, access_key, secret_key, date_from: datetime, date_to: datetime,
                fields=None, max_pages=50, progress=None):
    """Return a list of dicts {schema_name: value} for leads modified between the dates (UTC)."""
    fields = fields or DEFAULT_FIELDS
    host = host.replace("https://", "").replace("http://", "").strip("/")
    url = f"https://{host}/v2/LeadManagement.svc/Leads.RecentlyModified"
    params = {"accessKey": access_key, "secretKey": secret_key}
    columns = ",".join(dict.fromkeys(v for v in fields.values() if v))

    leads, page = [], 1
    while page <= max_pages:
        body = {
            "Parameter": {
                "FromDate": date_from.strftime("%Y-%m-%d %H:%M:%S"),
                "ToDate": date_to.strftime("%Y-%m-%d %H:%M:%S"),
            },
            "Columns": {"Include_CSV": columns},
            "Paging": {"PageIndex": page, "PageSize": PAGE_SIZE},
            "Sorting": {"ColumnName": "ProspectAutoId", "Direction": "1"},
        }
        try:
            r = requests.post(url, params=params, json=body, timeout=60)
        except requests.RequestException as e:
            raise LSQError(f"Could not reach LeadSquared ({host}): {e}") from e
        if r.status_code != 200:
            raise LSQError(f"LeadSquared returned {r.status_code}: {r.text[:300]}")
        data = r.json()
        batch = data.get("Leads") or []
        for lead in batch:
            leads.append({p.get("Attribute"): p.get("Value") for p in lead.get("LeadPropertyList", [])})
        # Each lead carries a "Total" attribute with the overall count
        try:
            total = int(leads[-1].get("Total") or 0) if leads else 0
        except (TypeError, ValueError):
            total = 0
        if progress:
            progress(len(leads), total)
        if len(batch) < PAGE_SIZE:
            break
        page += 1
    return leads
