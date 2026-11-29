from datetime import datetime
from decimal import Decimal, InvalidOperation
import pandas as pd

COLUMNS = ["file_name", "vendor_name", "bill_number", "bill_date", "item_description", "expense_category", "total_amount"]
MONEY = ["total_amount"]


def normalize_frame(df):
    df = df.copy()
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = 0.0 if col in MONEY else ""
    df = df[COLUMNS]
    for col in MONEY:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in set(COLUMNS) - set(MONEY):
        df[col] = df[col].fillna("").astype(str)
    return df


def parse_date(value):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(str(value).strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


def validate_rows(df, accounts):
    problems = []
    seen = set()
    for i, row in df.iterrows():
        errors = []
        if not str(row["vendor_name"]).strip():
            errors.append("missing vendor")
        if not str(row["bill_number"]).strip():
            errors.append("missing bill number")
        if not parse_date(row["bill_date"]):
            errors.append("invalid date")
        identity = (str(row["vendor_name"]).strip().casefold(), str(row["bill_number"]).strip().casefold())
        if identity in seen:
            errors.append("duplicate vendor and invoice number within batch")
        seen.add(identity)
        if str(row["expense_category"]) not in set(accounts.values()):
            errors.append("choose a valid category")
        try:
            total = Decimal(str(row["total_amount"]))
            if not total.is_finite():
                raise InvalidOperation
            if total <= 0:
                errors.append("total must be positive")
        except (InvalidOperation, ValueError, TypeError):
            errors.append("invalid amounts")
        if errors:
            problems.append((i + 1, ", ".join(errors)))
    if df.empty:
        problems.append((0, "No invoices to submit"))
    return problems
