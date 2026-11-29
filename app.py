"""Invoice Studio: local-only Gemini + QuickBooks Sandbox invoice workflow."""
from pathlib import Path
import hashlib
import html

import pandas as pd
import streamlit as st

from services.gemini_service import extract_invoices
from services.quickbooks_service import (
    auth_client, auth_url, complete_auth, qb_client, fetch_accounts, find_existing_bills, submit_bill
)
from utils.validation import COLUMNS, normalize_frame, validate_rows

st.set_page_config(page_title="AI-Powered Invoice Entry", page_icon="🎀", layout="wide")
css = Path(__file__).parent / "assets" / "styles.css"
if css.exists():
    st.markdown(f"<style>{css.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def secret(key, default=""):
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


CLIENT_ID = secret("CLIENT_ID")
CLIENT_SECRET = secret("CLIENT_SECRET")
REDIRECT_URI = secret("REDIRECT_URI", "http://localhost:8501")
GEMINI_API_KEY = secret("GEMINI_API_KEY")
GEMINI_MODEL = secret("GEMINI_MODEL", "gemini-2.5-flash")

st.session_state.setdefault("step", 1)
st.session_state.setdefault("submitted_keys", set())


def connected():
    return bool(st.session_state.get("refresh_token") and st.session_state.get("realm_id"))


def auth():
    return auth_client(CLIENT_ID, CLIENT_SECRET, REDIRECT_URI)


def connect_qb():
    client = auth()
    if not client or not connected():
        raise ValueError("Connect your QuickBooks Sandbox company first.")
    return qb_client(client, st.session_state)


def load_chart():
    qb = connect_qb()
    accounts = fetch_accounts(qb)
    if not accounts:
        raise ValueError("No eligible expense/COGS accounts were returned by QuickBooks.")
    st.session_state["accounts"] = accounts
    return accounts


def reset_batch():
    for key in ("review_df", "original_df", "last_results", "last_failures", "last_outcomes", "pending_submission", "review_duplicates"):
        st.session_state.pop(key, None)
    st.session_state["submitted_keys"] = set()
    st.session_state["batch_version"] = st.session_state.get("batch_version", 0) + 1
    st.session_state["step"] = 2


def next_step(n):
    st.session_state["step"] = n
    st.rerun()


def key_for(row):
    # Only protects against duplicate clicks within this session, not duplicates already in QuickBooks.
    fields = [str(st.session_state.get("realm_id", ""))]
    fields += [str(row.get(k, "")).strip() for k in
               ("vendor_name", "bill_number", "bill_date", "total_amount")]
    return hashlib.sha256("|".join(fields).encode()).hexdigest()


def process_submission(rows):
    """Submit new bills only; recheck duplicates immediately before each write."""
    accounts = st.session_state["accounts"]
    name_to_id = {name: aid for aid, name in accounts.items()}
    try:
        qb = connect_qb()
    except Exception as exc:
        st.error(f"QuickBooks connection failed: {exc}")
        return

    outcomes = []
    progress = st.progress(0)
    for index, row in enumerate(rows):
        try:
            result = submit_bill(
                row,
                name_to_id[str(row["expense_category"])],
                qb,
            )
            status = result["status"]
            if status.startswith("Created"):
                st.session_state["submitted_keys"].add(key_for(row))
            outcomes.append({
                "Invoice": row["bill_number"],
                "Vendor": row["vendor_name"],
                "Status": status,
                "QuickBooks ID": result["bill_id"],
                "Error": "",
            })
        except Exception as exc:
            outcomes.append({
                "Invoice": row.get("bill_number", ""),
                "Vendor": row.get("vendor_name", ""),
                "Status": "Failed",
                "QuickBooks ID": "",
                "Error": str(exc),
            })
        progress.progress((index + 1) / len(rows))

    st.session_state["last_outcomes"] = outcomes
    st.session_state.pop("pending_submission", None)
    st.rerun()


@st.dialog("Duplicate invoices found")
def confirm_duplicates():
    pending = st.session_state.get("pending_submission")
    if not pending:
        st.info("No pending submission.")
        return

    duplicates = pending["duplicates"]
    st.write(
        f"**{len(duplicates)} invoice(s) in this batch** match bills already "
        "in QuickBooks. Nothing has been submitted yet."
    )
    st.dataframe(pd.DataFrame(duplicates), hide_index=True, use_container_width=True)
    st.caption(
        "Row numbers refer to the review table. An invoice may match "
        "more than one existing QuickBooks bill. Existing bills will not be changed."
    )

    if st.button("Review CSV / edit invoices", type="primary", use_container_width=True):
        st.session_state.pop("pending_submission", None)
        st.session_state["review_duplicates"] = duplicates
        st.session_state["step"] = 3
        st.rerun()

    if st.button("Skip duplicates & submit new invoices", use_container_width=True):
        # Rechecks duplicates in submit_bill to avoid writing an existing bill.
        process_submission(pending["rows"])

    if st.button("Cancel", use_container_width=True):
        st.session_state.pop("pending_submission", None)
        st.rerun()


# OAuth redirect callback. Must run before displaying the wizard.
if "code" in st.query_params:
    try:
        client = auth()
        if client is None:
            raise ValueError("Missing Intuit application credentials")
        realm = st.query_params.get("realmId")
        if not realm:
            raise ValueError("Missing QuickBooks realmId")
        tokens = complete_auth(client, st.query_params["code"], realm)
        old_realm = st.session_state.get("realm_id")
        st.session_state.update(tokens)
        if old_realm != realm:
            st.session_state.pop("accounts", None)
            reset_batch()
        st.session_state["step"] = 2
        st.session_state["auth_notice"] = "Connected to QuickBooks Sandbox."
    except Exception as exc:
        st.session_state["auth_error"] = str(exc)
        st.session_state["step"] = 1
    finally:
        st.query_params.clear()

# Protect direct navigation to later stages.
if not connected():
    st.session_state["step"] = 1
elif st.session_state["step"] >= 3 and "review_df" not in st.session_state:
    st.session_state["step"] = 2

st.title("🎀 AI-Powered Invoice Entry")
st.caption(
    "Automated invoice extraction, expense classification "
    "& bill creation in QuickBooks Online"
)
step_names = ["Connect QuickBooks", "Upload & Extract", "Review & Edit", "Submit Bills"]
step_html = ['<div class="stepper">']
for number, label in enumerate(step_names, 1):
    status = "step-active" if number == st.session_state["step"] else ("step-done" if number < st.session_state["step"] else "")
    mark = "✓" if number < st.session_state["step"] else str(number)
    step_html.append(f'<div class="step-item {status}"><span class="step-circle">{mark}</span><span>{html.escape(label)}</span></div>')
step_html.append("</div>")
st.markdown("".join(step_html), unsafe_allow_html=True)

if notice := st.session_state.pop("auth_notice", None):
    st.success(notice)
if err := st.session_state.pop("auth_error", None):
    st.error(f"QuickBooks authentication failed: {err}")

with st.sidebar:
    st.subheader("Session")
    if connected():
        st.success("QuickBooks Sandbox connected")
        st.caption(f"Company ID: {st.session_state['realm_id']}")
        if st.button("Disconnect", use_container_width=True):
            for k in ("access_token", "refresh_token", "realm_id", "accounts", "submitted_keys"):
                st.session_state.pop(k, None)
            reset_batch()
            st.session_state["step"] = 1
            st.rerun()
    else:
        st.info("QuickBooks not connected")
    st.metric("Invoices in batch", len(st.session_state.get("review_df", [])))
    if connected() and st.button("Start new batch", use_container_width=True):
        reset_batch()
        st.rerun()

if st.session_state["step"] == 1:
    with st.container(border=True):
        st.header("Step 1 · Connect to QuickBooks Sandbox")
        st.write("Connect your own Intuit developer sandbox company before extracting invoices. Its chart of accounts will be used for AI-assisted classification.")
        if not auth():
            st.error("Missing CLIENT_ID or CLIENT_SECRET. Follow the README to create .streamlit/secrets.toml.")
        elif connected():
            st.success("Connected. You can continue.")
            if st.button("Next: Upload invoices →", type="primary"):
                next_step(2)
        else:
            authorization_url = auth_url(auth())

            st.markdown(
                f"""
                <a href="{html.escape(authorization_url, quote=True)}"
                target="_self"
                style="
                    display: inline-block;
                    background-color: #C86B96;
                    color: white;
                    padding: 12px 24px;
                    border-radius: 10px;
                    text-decoration: none;
                    font-weight: 600;
                ">
                Connect to QuickBooks Sandbox
                </a>
                """,
                unsafe_allow_html=True
            )

            st.caption(
                "Your Intuit app's redirect URI must match "
                "REDIRECT_URI in secrets.toml exactly."
            )

elif st.session_state["step"] == 2:
    with st.container(border=True):
        st.header("Step 2 · Upload & Extract")
        accounts = st.session_state.get("accounts")
        if not accounts:
            try:
                with st.spinner("Loading your QuickBooks chart of accounts..."):
                    accounts = load_chart()
            except Exception as exc:
                st.error(f"Could not load accounts: {exc}")
        if st.button("Refresh QuickBooks expense accounts"):
            try:
                load_chart()
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
        api_key = GEMINI_API_KEY or st.text_input("Gemini API key", type="password", help="Only used in this local session.")
        files = st.file_uploader("Upload invoice images or PDFs", type=["pdf", "png", "jpg", "jpeg"], accept_multiple_files=True)
        left, right = st.columns([1, 2])
        with left:
            if st.button("← Back", use_container_width=True):
                next_step(1)
        with right:
            clicked = st.button("Extract & classify invoices →", type="primary", use_container_width=True,
                                disabled=not (accounts and api_key and files))
        if clicked:
            with st.spinner("Gemini is extracting and classifying invoices..."):
                results, failures = extract_invoices(files, api_key, accounts, model_name=GEMINI_MODEL)
            st.session_state["last_failures"] = failures
            for failure in failures:
                st.error(f"Extraction error: {failure}")
            if results:
                df = normalize_frame(pd.DataFrame(results))
                st.session_state.pop("review_duplicates", None)
                st.session_state["original_df"] = df.copy(deep=True)
                st.session_state["review_df"] = df.copy(deep=True)
                st.session_state["batch_version"] = st.session_state.get("batch_version", 0) + 1
                next_step(3)
            else:
                st.warning("No invoices extracted. Check the files and API response.")

elif st.session_state["step"] == 3:
    with st.container(border=True):
        st.header("Step 3 · Review & Edit")
        st.write(
            "Review the AI-extracted invoice details before submission. "
            "You can edit any field directly in the table, including the "
            "expense account and invoice total. Expense account options are "
            "retrieved from your connected QuickBooks company."
        )
        accounts = st.session_state.get("accounts", {})
        df = st.session_state["review_df"]
        duplicates_to_review = st.session_state.get("review_duplicates", [])
        if duplicates_to_review:
            st.warning(
                f"{len(duplicates_to_review)} invoice(s) matched existing QuickBooks bills. "
                "Locate them by invoice number below, then edit or delete the rows."
            )
            st.dataframe(
                pd.DataFrame(duplicates_to_review),
                hide_index=True,
                use_container_width=True,
            )
        editor_key = f"invoice_editor_{st.session_state.get('batch_version', 0)}"
        edited = st.data_editor(
            df, key=editor_key, hide_index=True, num_rows="dynamic", height=460,
            use_container_width=True,
            column_config={
                "file_name": st.column_config.TextColumn("Source file", disabled=True),
                "vendor_name": st.column_config.TextColumn("Vendor / Company", required=True),
                "bill_number": st.column_config.TextColumn("Invoice #", required=True),
                "bill_date": st.column_config.TextColumn("Date (YYYY-MM-DD)", required=True),
                "item_description": st.column_config.TextColumn("Description"),
                "expense_category": st.column_config.SelectboxColumn("Expense category", options=sorted(set(accounts.values())), required=True),
                "total_amount": st.column_config.NumberColumn("Total", format="%.2f"),
            },
        )
        issues = validate_rows(edited, accounts)
        st.caption(f"{len(edited)} invoice(s) · Total: {pd.to_numeric(edited['total_amount'], errors='coerce').sum():,.2f}")
        if issues:
            for row_num, issue in issues:
                st.error(f"Row {row_num}: {issue}")
        st.download_button("Download reviewed CSV", data=edited.to_csv(index=False).encode("utf-8-sig"),
                           file_name="reviewed_invoices.csv", mime="text/csv")
        back, forward = st.columns([1, 2])
        with back:
            if st.button("← Back to upload", use_container_width=True):
                st.session_state["review_df"] = edited.copy(deep=True)
                next_step(2)
        with forward:
            if st.button("Confirm review & continue →", type="primary", use_container_width=True,
                         disabled=bool(issues)):
                st.session_state["review_df"] = edited.copy(deep=True)
                st.session_state.pop("review_duplicates", None)
                next_step(4)

elif st.session_state["step"] == 4:
    with st.container(border=True):

        st.header("Step 4 · Submit to QuickBooks Sandbox")

        df = st.session_state["review_df"]
        accounts = st.session_state.get("accounts", {})

        issues = validate_rows(df, accounts)

        if issues:
            st.error("Please correct the invoice data before submission.")

            if st.button("← Return to review"):
                next_step(3)

            st.stop()

        # Summary
        col1, col2 = st.columns(2)

        with col1:
            st.metric("Reviewed invoices", len(df))

        with col2:
            total_value = pd.to_numeric(
                df["total_amount"],
                errors="coerce"
            ).sum()

            st.metric("Total bill value", f"${total_value:,.2f}")

        # Invoice preview
        st.subheader("Bills to be created")

        st.dataframe(
            df[
                [
                    "vendor_name",
                    "bill_number",
                    "item_description",
                    "expense_category",
                    "total_amount"
                ]
            ],
            hide_index=True,
            use_container_width=True,
            column_config={
                "vendor_name": "Vendor",
                "bill_number": "Invoice #",
                "item_description": "Description",
                "expense_category": "Expense category",
                "total_amount": st.column_config.NumberColumn(
                    "Total",
                    format="$%.2f"
                )
            }
        )

        st.caption(
            "QuickBooks will receive the vendor, invoice number, "
            "date, description, selected expense account and final invoice total "
            "as one expense line. No separate GST calculation or tax code is submitted. "
            "The recorded bill total is checked against the reviewed total."
        )

        # CSV export
        st.download_button(
            "Download reviewed CSV",
            data=df.to_csv(index=False).encode("utf-8-sig"),
            file_name="reviewed_invoices.csv",
            mime="text/csv"
        )

        # Only consider invoices not yet processed in this Streamlit session.
        remaining = [
            row for row in df.to_dict(orient="records")
            if key_for(row) not in st.session_state["submitted_keys"]
        ]
        if not remaining:
            st.success("All invoices in this batch have been processed in this session.")

        back, forward = st.columns([1, 2])
        with back:
            if st.button("← Back to review", use_container_width=True):
                next_step(3)
        with forward:
            push = st.button(
                f"Submit {len(remaining)} invoice(s)",
                type="primary",
                use_container_width=True,
                disabled=not (remaining and connected()),
            )

        if push:
            try:
                qb = connect_qb()
                duplicates = []
                with st.spinner("Checking QuickBooks for existing invoices..."):
                    # The position is relative to the current review table,
                    # not just the filtered list of unsubmitted invoices.
                    review_rows = df.to_dict(orient="records")
                    for row_number, row in enumerate(review_rows, start=1):
                        if key_for(row) in st.session_state["submitted_keys"]:
                            continue
                        matches = find_existing_bills(
                            qb, row["vendor_name"], row["bill_number"]
                        )
                        if matches:
                            duplicates.append({
                                "Row": row_number,
                                "Source file": row.get("file_name", ""),
                                "Vendor": row["vendor_name"],
                                "Invoice #": row["bill_number"],
                                "Existing bill IDs": ", ".join(str(x.Id) for x in matches),
                                "Matches": len(matches),
                            })
                if duplicates:
                    st.session_state["pending_submission"] = {
                        "rows": remaining,
                        "duplicates": duplicates,
                    }
                    confirm_duplicates()
                else:
                    process_submission(remaining)
            except Exception as exc:
                st.error(f"Duplicate check failed: {exc}. No bills were submitted.")

        if st.session_state.get("last_outcomes"):
            st.subheader("Submission results")
            outcomes = st.session_state["last_outcomes"]
            created = sum(str(x["Status"]).startswith("Created") for x in outcomes)
            skipped = sum(x["Status"] == "Skipped - duplicate" for x in outcomes)
            st.write(f"Created: **{created}** · Skipped duplicates: **{skipped}**")
            st.dataframe(pd.DataFrame(outcomes), hide_index=True, use_container_width=True)
