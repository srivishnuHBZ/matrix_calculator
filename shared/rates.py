"""Waiver rates read from the Google Sheet. Calculators fall back to their built-in rates when it can't be read."""
from datetime import datetime, timedelta, timezone

import gspread
import streamlit as st

MYT = timezone(timedelta(hours=8))  # Malaysia has no DST, so a fixed offset is exact
SHEET_ID = "174gTvy4h4xixdQ6C0eod6wTF_dwSLfq5Y1porh8i4DI"
SHEET_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit"
COLUMN_KEYS = {
    "Principal Waiver (%)": "principalWaiverPercent",
    "Bank Fee Waiver (%)": "bankFeeWaiverPercent",
    "Interest Waiver (%)": "interestWaiverPercent",
    "Late Charges Waiver (%)": "lateChargesWaiverPercent",
}


def _num(value):
    number = float(str(value).replace("%", "").strip())
    return int(number) if number.is_integer() else number


def parse_matrix(rows):
    """CC/PL/HP tab rows -> {(has_principal, settlement, ageing, period): {waiverKey: %}}."""
    table, has_principal, headers = {}, None, None
    for row in rows:
        first = row[0].strip() if row else ""
        if first.startswith("With Principal"):
            has_principal = True
        elif first.startswith("Without Principal"):
            has_principal = False
        elif first == "Settlement Type":
            headers = [h.strip() for h in row]
        elif first and has_principal is not None and headers:
            r = dict(zip(headers, (c.strip() for c in row)))
            key = (has_principal, r["Settlement Type"], r["Ageing"], r["Repayment Period"])
            table[key] = {COLUMN_KEYS[h]: _num(r[h]) for h in headers if h in COLUMN_KEYS}
    return table


def parse_tabs(tabs):
    """All tabs' rows (by tab title) -> the rates dict the calculators use."""
    cc_tiers = [(_num(r[0]), _num(r[2]), r[1].strip(), _num(r[3]), _num(r[4]))
                for r in tabs["CC Campaigns"][2:] if r and r[0].strip()]
    return {
        "CC": parse_matrix(tabs["CC"]),
        "PL": parse_matrix(tabs["PL"]),
        "HP": parse_matrix(tabs["HP"]),
        # (ageing above yrs, principal %, tier, bank fee %, interest %), highest tier first
        "cc_campaign": sorted(cc_tiers, reverse=True),
        # name -> (principal & other charges % for <=5, 5-10, >10 yrs, interest & late charges %)
        "hp_campaign": {r[0].strip(): tuple(_num(v) for v in r[1:5])
                        for r in tabs["HP Campaigns"][2:] if r and r[0].strip()},
    }


@st.cache_data(show_spinner=False)
def _fetch_rates():
    client = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
    book = client.open_by_key(SHEET_ID)
    rates = parse_tabs({ws.title: ws.get_all_values() for ws in book.worksheets()})
    rates["pulled_at"] = datetime.now(MYT)
    return rates


def refresh_rates():
    """Drop the cached rates so the next get_rates() pulls from the sheet again."""
    _fetch_rates.clear()
    st.session_state.pop("rates_sheet_warned", None)


def get_rates():
    """Rates from the sheet (cached until refreshed), or None so callers use their built-in rates."""
    try:
        return _fetch_rates()
    except Exception as e:  # missing secrets, no access, network, or a malformed tab
        if not st.session_state.get("rates_sheet_warned"):
            st.session_state.rates_sheet_warned = True
            st.warning(f"Couldn't load rates from the Google Sheet, using built-in rates. ({type(e).__name__}: {e})", icon="⚠️")
        return None


def lookup_rates(product, has_principal, settlement_type, ageing, repayment_period):
    """Sheet row for this case ('Any' repayment period matches all), or None."""
    rates = get_rates()
    if not rates:
        return None
    table = rates[product]
    return (table.get((has_principal, settlement_type, ageing, repayment_period))
            or table.get((has_principal, settlement_type, ageing, "Any")))
