# AI-Powered Invoice Entry for QuickBooks Online

A Python and Streamlit application that uses Google Gemini to extract invoice details from PDFs and images, suggest expense accounts, and create bills in QuickBooks Online. Users can review and edit extracted data before submission.

**This repository runs against QuickBooks Online Sandbox only.** It is a working test-environment application, not the original production deployment.

## Background

I originally developed and deployed an AI-assisted invoice-entry tool during my accounting internship at **Venture Consulting Pte Ltd**, integrating it with the company's live QuickBooks Online environment.

This repository is a **publicly shareable sandbox adaptation** of that workflow. It retains the core extraction-to-bill-entry functionality while avoiding the disclosure of company data, production credentials, or the original production code. I also used this iteration to experiment with:

- **Step-by-step navigation:** A four-stage workflow instead of one long page.
- **Duplicate handling:** Checks against existing QuickBooks bills, with options to review or skip matches before submitting new bills.
- **UI design:** Changes to layout, styling, and feedback to make batch processing easier to follow.

The editable invoice review table was already part of the original workflow.

## Demo — End-to-End Workflow

<!-- Add your screen recording here. For example, place a GIF at assets/workflow-demo.gif and uncomment the next line. -->
<!-- ![Sandbox workflow demo](assets/workflow-demo.gif) -->

**Screen recording coming soon.** It will show connecting to a QuickBooks Sandbox company, uploading invoices, reviewing Gemini's extracted fields and suggested expense accounts, handling duplicates, and creating bills in QuickBooks.

## Features

- Batch extraction from PDF, PNG, and JPEG invoices using Gemini structured output.
- Expense-account suggestions based on the connected sandbox company's chart of accounts.
- Editable review table and CSV download before submission.
- QuickBooks OAuth 2.0 connection, vendor lookup/creation, and bill entry.
- Duplicate checks using vendor and invoice number, with review/skip options.

## How It Works

```text
Invoice PDFs / images
        |
        v
Gemini extraction + account suggestion <--- QuickBooks chart of accounts
        |
        v
Streamlit review and CSV export
        |
        v
Duplicate check against QuickBooks
        |
        v
Create new bills in QuickBooks Sandbox
```

The code is organised into `app.py` (Streamlit workflow), `services/gemini_service.py` (extraction), `services/quickbooks_service.py` (OAuth and accounting API), and `utils/validation.py` (data checks). The interface theme is configured in `.streamlit/config.toml` and `assets/styles.css`.

## Run Locally

**Prerequisites:** Python, a Google Gemini API key, and an Intuit Developer app with a QuickBooks Online Sandbox company and development credentials.

1. Clone this repository and enter its folder:

   ```bash
   git clone https://github.com/YOUR-USERNAME/YOUR-REPOSITORY.git
   cd YOUR-REPOSITORY
   ```

2. (Recommended) Create a virtual environment and install dependencies:

   ```bash
   python -m venv .venv
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   # macOS/Linux: source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```

3. Copy the credentials template into a private secrets file:

   ```powershell
   # Windows PowerShell
   Copy-Item .streamlit/secrets.toml.example .streamlit/secrets.toml
   ```

   On macOS/Linux, use `cp .streamlit/secrets.toml.example .streamlit/secrets.toml`.

4. Edit `.streamlit/secrets.toml` with your own **development/sandbox** Client ID, Client Secret, Gemini API key, and redirect URI. Register the **exact same redirect URI** in your Intuit Developer app's development OAuth settings. For the default local setup, use `http://localhost:8501`. Do not commit your secrets file.

5. Start the application:

   ```bash
   python -m streamlit run app.py
   ```

   Open `http://localhost:8501`, connect your sandbox company, and follow the four steps.

## Scope and Limitations

- **Sandbox only:** This public version is configured for test-company transactions; it is not presented as production-ready.
- **Tax:** The app submits the reviewed invoice total as one expense line. It does not separately configure GST or input-tax accounting; check tax treatment in QuickBooks.
- **Invoice granularity:** One expense account and one expense line per invoice; mixed-category invoices need manual review.
- **Duplicates:** Matching uses vendor and invoice number. Differences in extracted vendor names or invoice numbers can prevent a match; this is not a guarantee against all duplicate entries.
- **AI accuracy:** Extracted values and classifications should be checked before submission.

## Security

The repository should include `.streamlit/secrets.toml.example`, **not** your real `.streamlit/secrets.toml`. Never commit API keys, OAuth tokens, production company data, or real customer invoices.
