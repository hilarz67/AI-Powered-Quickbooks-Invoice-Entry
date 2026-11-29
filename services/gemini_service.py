from google import genai
from google.genai import types
from pydantic import BaseModel, Field


class Invoice(BaseModel):
    vendor_name: str = Field(description="Supplier or company shown on invoice")
    bill_number: str = Field(description="Invoice number, empty string if absent")
    bill_date: str = Field(description="YYYY-MM-DD date or empty string if missing")
    item_description: str = Field(
        description=(
            "A very short, high-level description of the purchased goods. "
            "Prefer a single category word, such as Groceries, Condiments, "
            "Pork, Chicken, Eggs, Vegetables, Beverages, or Packaging. "
            "Use at most 3 words. Do not list individual products, "
            "brands, quantities, or specific item names."
        )
    )
    suggested_account_id: str = Field(description="One of the provided account IDs, or empty if uncertain")
    total_amount: float = Field(description="Final total payable")


class Batch(BaseModel):
    bills: list[Invoice]


def extract_invoices(files, api_key, accounts, model_name="gemini-2.5-flash"):
    client = genai.Client(api_key=api_key)
    choices = "\n".join(f"{aid} | {name}" for aid, name in accounts.items())
    prompt = (
        "Extract each separate invoice using the response schema. "

        "Do not invent missing text or amounts. "
        "Extract the final amount payable (including any taxes or charges shown) as total_amount. "

        "For item_description, provide a concise, high-level "
        "summary of what was purchased. "
        "Prefer ONE category word whenever possible. "
        "Examples: Groceries, Condiments, Pork, Chicken, Eggs, "
        "Vegetables, Beverages, Seafood, Packaging, Stationery. "
        "Use a maximum of 3 words. "
        "Do not list individual products, brands, quantities, "
        "or detailed item descriptions. "
        "For invoices containing multiple types of food, "
        "use a broad category such as Groceries. "
        "For non-food invoices, use an appropriate short category. "

        "Choose suggested_account_id ONLY from the eligible "
        "QuickBooks account IDs below, based on the purchase. "
        "If uncertain, use an empty string. "
        "Do not invent account IDs. "

        "Dates should be YYYY-MM-DD where possible. "
        "For complex multi-category invoices, leave the "
        "account uncertain for manual review.\n"

        f"Eligible accounts (ID | name):\n{choices}"
    )
    results, failures = [], []
    for f in files:
        try:
            extension = f.name.lower().rsplit(".", 1)[-1]
            mime = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}[extension]
            part = types.Part.from_bytes(data=f.getvalue(), mime_type=mime)
            response = client.models.generate_content(
                model=model_name, contents=[part, prompt],
                config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=Batch),
            )
            parsed = Batch.model_validate_json(response.text)
            for bill in parsed.bills:
                row = bill.model_dump()
                aid = str(row.pop("suggested_account_id", ""))
                row["expense_category"] = accounts.get(aid, "")
                row["file_name"] = f.name
                results.append(row)
        except Exception as exc:
            failures.append(f"{f.name}: {exc}")
    return results, failures
