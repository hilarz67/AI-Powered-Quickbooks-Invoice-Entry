from intuitlib.client import AuthClient
from intuitlib.enums import Scopes
from quickbooks import QuickBooks
from quickbooks.objects.account import Account
from quickbooks.objects.bill import Bill
from quickbooks.objects.vendor import Vendor
from utils.validation import parse_date


def auth_client(client_id, client_secret, redirect_uri):
    if not client_id or not client_secret:
        return None
    return AuthClient(client_id=client_id, client_secret=client_secret,
                      environment="sandbox", redirect_uri=redirect_uri)


def auth_url(client):
    return client.get_authorization_url(scopes=[Scopes.ACCOUNTING])


def complete_auth(client, code, realm_id):
    client.get_bearer_token(code, realm_id=realm_id)
    return {"access_token": client.access_token, "refresh_token": client.refresh_token, "realm_id": realm_id}


def qb_client(client, state):
    client.refresh_token = state["refresh_token"]
    client.refresh()
    state["access_token"] = client.access_token
    state["refresh_token"] = client.refresh_token
    return QuickBooks(auth_client=client, access_token=client.access_token,
                      refresh_token=client.refresh_token, company_id=state["realm_id"], minorversion=75)


def fetch_accounts(qb):
    allowed = {"Expense", "Cost of Goods Sold", "Other Expense"}
    return {str(a.Id): str(getattr(a, "FullyQualifiedName", None) or a.Name)
            for a in Account.all(qb=qb)
            if getattr(a, "AccountType", None) in allowed
            and getattr(a, "Active", True) not in (False, "false", "False")}



def find_existing_bills(qb, vendor_name, bill_number):
    """Return ALL existing bills matching vendor ID and document number.

    Multiple matches are duplicates, not a lookup error. Query failures
    still propagate and prevent submission.
    """
    name = str(vendor_name).strip()
    number = str(bill_number).strip()
    if not name or not number:
        raise ValueError("Vendor name and invoice number are required")

    vendors = Vendor.filter(DisplayName=name, qb=qb)
    if not vendors:
        return []
    vendor_ids = {str(v.Id) for v in vendors}
    matches = Bill.filter(DocNumber=number[:21], qb=qb)
    return [
        bill for bill in matches
        if str(getattr(getattr(bill, "VendorRef", None), "value", "")) in vendor_ids
    ]


def find_existing_bill(qb, vendor_name, bill_number):
    """Compatibility helper; returns the first match, if any."""
    matches = find_existing_bills(qb, vendor_name, bill_number)
    return matches[0] if matches else None


def get_vendor(name, qb):
    matches = Vendor.filter(DisplayName=name, qb=qb)
    if matches:
        return str(matches[0].Id)
    vendor = Vendor()
    vendor.DisplayName = name
    saved = vendor.save(qb=qb)
    return str(getattr(saved, "Id", None) or vendor.Id)


def submit_bill(row, account_id, qb):
    """Create one gross-amount expense line; no explicit GST tax treatment.

    Recheck QuickBooks for an existing vendor/invoice-number match immediately
    before writing. Read the saved bill back to identify unexpected totals.
    """
    existing = find_existing_bill(qb, row["vendor_name"], row["bill_number"])
    if existing is not None:
        return {"status": "Skipped - duplicate", "bill_id": str(existing.Id)}
    vendor_id = get_vendor(str(row["vendor_name"]).strip(), qb)

    payload = {
        "VendorRef": {"value": vendor_id},
        "DocNumber": str(row["bill_number"]).strip()[:21],
        "TxnDate": parse_date(row["bill_date"]),
        "Line": [{
            "Amount": float(row["total_amount"]),
            "DetailType": "AccountBasedExpenseLineDetail",
            "Description": str(row["item_description"]).strip(),
            "AccountBasedExpenseLineDetail": {
                "AccountRef": {"value": str(account_id)},
            },
        }],
    }
    bill = Bill.from_json(payload)
    bill.save(qb=qb)
    bill_id = str(getattr(bill, "Id", ""))
    if not bill_id:
        raise RuntimeError("QuickBooks returned no bill ID; check the company before retrying")

    # This readback is not a GST calculation; it verifies the recorded gross total.
    saved = Bill.get(bill_id, qb=qb)
    actual = getattr(saved, "TotalAmt", None)
    if actual is None:
        return {"status": "Created - verify total", "bill_id": bill_id}
    from decimal import Decimal
    if abs(Decimal(str(actual)) - Decimal(str(row["total_amount"]))) > Decimal("0.02"):
        return {"status": "Created - total mismatch", "bill_id": bill_id}
    return {"status": "Created", "bill_id": bill_id}
