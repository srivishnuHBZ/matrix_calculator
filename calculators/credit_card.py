import base64
import io
import json
import math
import re
import zipfile
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo
from msoffcrypto.format.ooxml import OOXMLFile
import openpyxl
import streamlit as st
import pandas as pd
from shared.rates import get_rates, lookup_rates

# Built-in fallback for the sheet's "CC Campaigns" tab. Bank "New Matrix" (Lump Sum 1 month only):
# (ageing above yrs, principal waiver % for principal > 0, tier, bank fee %, interest %)
NEW_MATRIX_TIERS_CC = [(20, 40, "> 20 yrs", 100, 100), (15, 30, ">15-20 yrs", 100, 100), (10, 20, ">10-15 yrs", 100, 100), (7, 10, ">7-10 yrs", 100, 100)]

def get_new_matrix_waiver_cc(years_since_co, principal_outstanding):
    """New Matrix waivers, or None if ageing is below the lowest tier (normal rates apply)."""
    rates = get_rates()
    for above, pct, tier, fee, interest in (rates["cc_campaign"] if rates else NEW_MATRIX_TIERS_CC):
        if years_since_co > above:
            return {
                'principalWaiverPercent': pct if principal_outstanding > 0 else 0,
                'bankFeeWaiverPercent': fee,
                'interestWaiverPercent': interest,
                'tier': tier
            }
    return None

def get_waiver_percentage(settlement_type, repayment_period, ageing_classification, principal_outstanding):
    """Sheet rate if available, else built-in. Built-in always runs so its warnings still show."""
    builtin = _builtin_waiver_cc(settlement_type, repayment_period, ageing_classification, principal_outstanding)
    return lookup_rates("CC", principal_outstanding > 0, settlement_type, ageing_classification, repayment_period) or builtin

def _builtin_waiver_cc(settlement_type, repayment_period, ageing_classification, principal_outstanding):
    # """Returns: dict: {'bankFeeWaiverPercent': %, 'interestWaiverPercent': %}"""
    
    has_principal = principal_outstanding > 0
    
    if settlement_type == "Lump Sum":
        # Without Principal <=0
        if not has_principal:  
            if ageing_classification == "<5 years":
                if repayment_period == "1 month":
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 75}
                elif repayment_period == "3 months":
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 50}
                    
            elif ageing_classification == "5-10 years":
                if repayment_period == "1 month":
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 80}
                elif repayment_period == "3 months":
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 70}
                    
            elif ageing_classification == ">10 years":
                if repayment_period == "1 month":
                    return {'bankFeeWaiverPercent': 80, 'interestWaiverPercent': 100}
                elif repayment_period == "3 months":
                    return {'bankFeeWaiverPercent': 80, 'interestWaiverPercent': 100}
        
        # With Principal > 0
        if ageing_classification == "<5 years":
            if repayment_period == "1 month":
                return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 65}
            elif repayment_period == "3 months":
                return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 45}
                
        elif ageing_classification == "5-10 years":
            if repayment_period == "1 month":
                return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 75}
            elif repayment_period == "3 months":
                return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 65}
                
        elif ageing_classification == ">10 years":
            if repayment_period == "1 month":
                return {'bankFeeWaiverPercent': 80, 'interestWaiverPercent': 100}
            elif repayment_period == "3 months":
                return {'bankFeeWaiverPercent': 70, 'interestWaiverPercent': 100}
                
    elif settlement_type == "ATP":
        # Without Principal <=0
        if not has_principal: 
            if ageing_classification == "<5 years":
                if repayment_period == "< 2 years":
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 50}
                elif repayment_period == "2-5 years":
                    st.error('Warning: Installments exceeding 2 years are not allowed for cases with zero principal. Please choose the < 2 years option!', icon='⚠️')
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 0}
                elif repayment_period == "> 5-7 years":
                    st.error('Warning: Installments exceeding 2 years are not allowed for cases with zero principal. Please choose the < 2 years option!', icon='⚠️')
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 0}
                    
            elif ageing_classification == "5-10 years":
                if repayment_period == "< 2 years":
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 75}
                elif repayment_period == "2-5 years":
                    st.error('Warning: Installments exceeding 2 years are not allowed for cases with zero principal. Please choose the < 2 years option!', icon='⚠️')
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 0}
                elif repayment_period == "> 5-7 years":
                    st.error('Warning: Installments exceeding 2 years are not allowed for cases with zero principal. Please choose the < 2 years option!', icon='⚠️')
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 0}
                    
            elif ageing_classification == ">10 years":
                if repayment_period == "< 2 years":
                    return {'bankFeeWaiverPercent': 50, 'interestWaiverPercent': 90}
                elif repayment_period == "2-5 years":
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 0}
                elif repayment_period == "> 5-7 years":
                    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 0}
        
        # Principal > 0
        if ageing_classification == "<5 years":
            if repayment_period == "< 2 years":
                return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 40}
            elif repayment_period == "2-5 years":
                return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 25}
            elif repayment_period == "> 5-7 years":
                return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 10}
                
        elif ageing_classification == "5-10 years":
            if repayment_period == "< 2 years":
                return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 60}
            elif repayment_period == "2-5 years":
                return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 30}
            elif repayment_period == "> 5-7 years":
                return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 20}
                
        elif ageing_classification == ">10 years":
            if repayment_period == "< 2 years":
                return {'bankFeeWaiverPercent': 75, 'interestWaiverPercent': 100}
            elif repayment_period == "2-5 years":
                return {'bankFeeWaiverPercent': 50, 'interestWaiverPercent': 100}
            elif repayment_period == "> 5-7 years":
                return {'bankFeeWaiverPercent': 25, 'interestWaiverPercent': 100}
    
    return {'bankFeeWaiverPercent': 0, 'interestWaiverPercent': 0}

EXPORT_TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "cc_export_template.xlsx"

def _first_col(cif_data, *keywords):
    """Unique values of the first column whose name contains a keyword, joined by '/'."""
    for col in cif_data.columns:
        if any(k in col.lower() for k in keywords):
            vals = cif_data[col].dropna().astype(str).str.strip().unique()
            return "/".join(v for v in vals if v) or None
    return None

def _xl_num(x):
    """Number as Excel shows it when joined into text with & (2000 -> '2000', 2000.5 -> '2000.5')."""
    return f"{x:.15g}"

def _yearfrac_30_360(d1, d2):
    """Excel YEARFRAC basis 0 (US 30/360), d1 <= d2."""
    last_feb = lambda d: d.month == 2 and (d + pd.Timedelta(days=1)).month == 3
    a, b = d1.day, d2.day
    if a == 31 and b == 31: a = b = 30
    elif a == 31: a = 30
    elif a == 30 and b == 31: b = 30
    elif last_feb(d1) and last_feb(d2): a = b = 30
    elif last_feb(d1): a = 30
    return ((d2.year - d1.year) * 360 + (d2.month - d1.month) * 30 + (b - a)) / 360

def _cache_formula_values(xlsx, cached):
    """Write cached results into the empty <v> of formula cells openpyxl saved; formulas are kept."""
    zin, out = zipfile.ZipFile(xlsx), io.BytesIO()
    sheet = "xl/worksheets/sheet1.xml"
    xml = zin.read(sheet).decode()
    for ref, v in cached.items():
        attr = ' t="str"' if isinstance(v, str) else ""
        xml, n = re.subn(rf'<c r="{ref}"([^>]*)><f>(.*?)</f><v\s*/?>(?:</v>)?',
                         lambda m: f'<c r="{ref}"{m[1]}{attr}><f>{m[2]}</f><v>{escape(str(v))}</v>', xml, count=1)
        assert n == 1, f"formula cell {ref} not found in template"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, xml if item.filename == sheet else zin.read(item.filename))
    out.seek(0)
    return out

def build_export_cc(cif_data, f, password):
    """Fill row 2 of the bank's CC waiver template. Formula cells in the template are kept so Excel recalculates them."""
    wb = openpyxl.load_workbook(EXPORT_TEMPLATE)
    ws = wb["CC"]
    now = datetime.now(ZoneInfo("Asia/Kuala_Lumpur"))
    # shortcut: name/card/limit columns found by keyword since the CC upload layout isn't fixed; pin exact names once known.
    limit = pd.to_numeric(cif_data[c], errors="coerce").sum() if (c := next((c for c in cif_data.columns if "limit" in c.lower()), None)) else None
    values = {
        "A2": 1, "B2": "PROCLASS", "C2": now.replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0),
        "D2": "AM" if now.hour < 12 else "PM",
        "E2": str(cif_data["CIF No."].iloc[0]),
        "F2": f["name"] or None,
        "G2": "/".join(cif_data["Account No"].astype(str).unique()),
        "H2": f["cards"] or None,
        "I2": f["write_off_date"].to_pydatetime() if f["write_off_date"] is not None else None,
        "J2": limit,
        "K2": f["principal"], "L2": f["current_os"],
        "P2": "LUMP SUM" if f["settlement_type"] == "Lump Sum" else "ATP",
        "Q2": f["proposed"], "S2": f["months"], "U2": f["proposed"] / f["months"],
        "T2": datetime.combine(f["tier1_start"], datetime.min.time()) if f["tier1_start"] else None,
        "Z2": "N", "AA2": "NIL", "AB2": "NIL", "AC2": "NIL", "AD2": "NIL", "AE2": "NIL", "AF2": "SAVING",
        "AI2": "Y", "AJ2": "NO", "AK2": "NO",
        "AG2": f["contact"] or None, "AH2": f["email"] or None,
        "AV2": f["interest_pct"], "AW2": 1, "AX2": f["fee_pct"], "AZ2": f["principal_pct"],
        # App's operating costs are user-editable, so write values over the template's BA formula.
        "BA2": f["op_pos"], "BB2": f["op_neg"],
    }
    for ref, v in values.items():
        ws[ref].value = v
    wb.calculation.fullCalcOnLoad = True
    plain, enc = io.BytesIO(), io.BytesIO()
    wb.save(plain)
    # Protected View (downloaded files) shows formula cells blank unless a cached value is stored, so mirror the template's math.
    K, L, Q, S = f["principal"], f["current_os"], f["proposed"], f["months"]
    I, C = values["I2"], values["C2"]
    AR = L - K
    N = L * 0.18 * 31 / 365 * (S + 6)
    BC = AR * 0.6 * (1 - f["interest_pct"]) + AR * 0.1 * (1 - f["fee_pct"]) + K * (1 - f["principal_pct"]) + f["op_pos"] + f["op_neg"]
    plain = _cache_formula_values(plain, {
        "M2": AR, "N2": N, "O2": L + N, "R2": L + N - Q, "AR2": AR, "AS2": AR * 0.6, "AT2": AR * 0.3, "AU2": AR * 0.1,
        "AY2": K, "BC2": BC, "BD2": "Yes" if Q >= BC else "No",
        "AL2": f"Recommend to accept RM {_xl_num(Q)}" + (
            " as full and final settlement." if (K == 0 and S == 1) or (not (K == 0 and S > 1) and values["P2"] == "LUMP SUM")
            else (" \xa0in " if K == 0 and S > 1 else " in ") + f"{_xl_num(S)} installments as full and final settlement."),
        **({} if not isinstance(I, datetime) else {"BE2": (BE := math.ceil(round(_yearfrac_30_360(*sorted([I, C])) * 12, 9))),
                                                   "BF2": f"{BE // 12} years and {BE % 12} months"}),
    })
    OOXMLFile(plain).encrypt(password, enc)
    return enc.getvalue(), f"PROCLASS- CC WAIVED & CLOSED DATED {now:%d.%m.%Y}.xlsx"

@st.dialog("Export to Excel", width="large", dismissible=False)
def export_dialog_cc(cif_data, figures):
    # Text inputs only commit on Enter/blur, so a direct download could miss the last typed value.
    # Submitting the form commits everything first; the file is built from those values.
    # Non-dismissible dialogs lose the built-in X, so pin our own close button in its spot and centre the dialog vertically.
    st.html("""<style>
    div[data-testid="stDialog"] div:has(> div[role="dialog"]) { align-items: center; min-height: 100%; }
    div[role="dialog"] .st-key-export_cc_close { position: absolute; top: 1.4rem; right: 1.75rem; width: auto; z-index: 1; }
    </style>""")
    if st.button("✕", key="export_cc_close", type="tertiary", help="Close"):
        st.rerun()  # full rerun closes the dialog
    st.caption("Check the details below, then download the file.")
    with st.form("export_cc"):
        c1, c2 = st.columns(2)
        name = c1.text_input("Cardholder Name", value=_first_col(cif_data, "name") or "")
        cards = c2.text_input("Card Numbers", value=_first_col(cif_data, "card") or "", help="Separate multiple cards with /")
        c1, c2, c3 = st.columns(3)
        tier1_start = c1.date_input("Tier 1 Start Date", value=None, format="DD/MM/YYYY")
        contact = c2.text_input("Contact Number", placeholder="Optional")
        email = c3.text_input("Email Address", placeholder="Optional")
        prepared = st.form_submit_button("📥 Download Excel", type="primary", width='stretch')
    # Copy the text on the click itself; browsers block clipboard writes that happen after the rerun.
    st.html("""<script>
    if (!window.ccCopyHooked) {
        window.ccCopyHooked = true;
        document.addEventListener("click", e => {
            const b = e.target.closest('div[role="dialog"] button');
            if (b && b.innerText.includes("Download Excel")) navigator.clipboard.writeText("Dca_2027").catch(() => {});
        }, true);
    }
    </script>""", unsafe_allow_javascript=True)
    if prepared:
        password = st.secrets.get("EXPORT_PASSWORD")
        if not password:
            st.error("Export disabled: EXPORT_PASSWORD is not set in Streamlit secrets.")
        else:
            data, file_name = build_export_cc(cif_data, {**figures, "name": name.strip(), "cards": cards.strip(),
                                                         "tier1_start": tier1_start, "contact": contact.strip(), "email": email.strip()}, password)
            # One click: the form commits the typed values, then this script saves the freshly built file.
            # (st.download_button needs the file before the click, which forced a separate Prepare step.)
            st.html(f"""<script>(() => {{
                const bytes = Uint8Array.from(atob("{base64.b64encode(data).decode()}"), c => c.charCodeAt(0));
                const a = document.createElement("a");
                a.href = URL.createObjectURL(new Blob([bytes], {{type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}}));
                a.download = {json.dumps(file_name)};
                a.click();
            }})()</script>""", unsafe_allow_javascript=True)
            st.success("Downloaded! Password copied — just press Ctrl+V in Excel.")

def validate_columns(cif_data):
    """Validate that required columns exist for Credit Card calculations"""
    required_columns = [
        'Current O/S Balance (Customer Level)',
        'Total Write Off Amount',
        'Write Off Date'
    ]
    
    missing = [col for col in required_columns if col not in cif_data.columns]
    
    if missing:
        st.error(f"Missing required columns for Credit Card: {', '.join(missing)}")
        return False
    
    return True

def run_credit_card_calculator(cif_data):
    """Main Credit Card calculator logic"""
    
    if not validate_columns(cif_data):
        return
    
    # --- CALCULATION FOR PRINCIPAL, O/S BALANCE & AGEING DATE --- #
    principal_outstanding = cif_data['Net Charge Off'].sum(skipna=True) if 'Net Charge Off' in cif_data else 0
    # from old app.py
    # current_os_balance = cif_data['Current O/S Balance (Customer Level)'].iloc[0] if 'Current O/S Balance (Customer Level)' in cif_data and not cif_data['Current O/S Balance (Customer Level)'].empty else 0
    current_os_balance = cif_data['Current O/S Balance (Customer Level)'].iloc[0] if not cif_data['Current O/S Balance (Customer Level)'].empty else 0
    
    ageing_classification = "N/A"
    latest_writeoff_date = None
    years_diff = None
    if 'Write Off Date' in cif_data and not cif_data['Write Off Date'].dropna().empty:
        latest_writeoff_date = pd.to_datetime(cif_data['Write Off Date']).max()
        years_diff = (pd.Timestamp.today() - latest_writeoff_date).days / 365
        
        if years_diff < 5:
            ageing_classification = "<5 years"
        elif 5 <= years_diff <= 10:
            ageing_classification = "5-10 years"
        else:
            ageing_classification = ">10 years"
    
    # Display metrics
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Principal Outstanding (Net Charge Off)", f"{principal_outstanding:,.2f}")
    with col2:
        st.metric("Total Current Outstanding Balance", f"{current_os_balance:,.2f}")
    with col3:
        st.metric("Ageing from Charge Off Date",
                ageing_classification if years_diff is None else f"{ageing_classification} ({years_diff:.1f} yrs)",
                help=f"Latest Write Off Date: {latest_writeoff_date.date() if latest_writeoff_date else 'N/A'}")
    
    # --- SETTLEMENT TYPE AND REPAYMENT PERIOD DROPDOWN  --- #
    col1, col2, col3 = st.columns(3)
    with col1:
        # Dropdown 1: Settlement Type
        settlement_type = st.selectbox(
            "Proposed Settlement Type",
            options=["", "Lump Sum", "ATP"],
            key="settlement_type_cc"
        )

    with col2:
        # Dropdown 2: Repayment Period (depends on Settlement Type)
        repayment_options = []
        if settlement_type == "Lump Sum":
            repayment_options = ["1 month", "3 months"]
        elif settlement_type == "ATP":
            repayment_options = ["< 2 years", "2-5 years", "> 5-7 years"]

        repayment_period = st.selectbox(
            "Repayment Period",
            options=[""] + repayment_options,
            disabled=(settlement_type == ""),
            key="repayment_period_cc"
        )

    with col3:
        campaign = st.selectbox(
            "Waiver Campaign",
            options=["Normal", "New Matrix"],
            disabled=(settlement_type != "Lump Sum"),
            help="New Matrix applies to 1-month Lump Sum with ageing above 7 years.",
            key="waiver_campaign_cc"
        )
    if settlement_type != "Lump Sum":
        campaign = "Normal"  # disabled selectbox keeps its old value

    if not repayment_period:
        return

    # --- WAIVER PERCENTAGE & INTEREST CALCULATION --- #
    waivers = None
    if campaign == "New Matrix":
        if repayment_period != "1 month":
            st.warning("New Matrix applies to 1-month Lump Sum only. Normal rates used.", icon="⚠️")
        elif years_diff is None:
            st.warning("No Write Off Date found, so ageing can't be determined. Normal rates used.", icon="⚠️")
        else:
            waivers = get_new_matrix_waiver_cc(years_diff, principal_outstanding)
            if waivers:
                st.info(f"New Matrix applied ({waivers['tier']})")
            else:
                st.info(f"Ageing {years_diff:.1f} yrs: New Matrix starts above 7 years. Normal rates used.")
    if waivers is None:
        waivers = get_waiver_percentage(settlement_type, repayment_period, ageing_classification, principal_outstanding)
    principal_waiver_pct = waivers.get('principalWaiverPercent', 0)
    bank_fee_waiver_percent_display = f"{waivers['bankFeeWaiverPercent']}%"
    interest_waiver_percent_display = f"{waivers['interestWaiverPercent']}%"
    
    # Calculate interest-related metrics
    total_interest = current_os_balance - principal_outstanding
    projected_interest_60 = total_interest * 0.60
    projected_late_fee_30 = total_interest * 0.30
    projected_bank_fees_10 = total_interest * 0.10

    # Display waivers and projections
    cols = st.columns(8) 
    with cols[0]:
        st.metric("Waiver % in Fees paid by Bank", bank_fee_waiver_percent_display)
    with cols[1]:
        st.metric("Waiver % on Interest", interest_waiver_percent_display)
    with cols[2]:
        st.metric("Total Interest / Late Charge / Other Charges", f"{total_interest:,.2f}")
    with cols[3]:
        st.metric("Projected Interest (60%)", f"{projected_interest_60:,.2f}")
    with cols[4]:
        st.metric("Projected Late Fee (30%)", f"{projected_late_fee_30:,.2f}")
    with cols[5]:
        st.metric("Projected Fees paid by Bank (10%)", f"{projected_bank_fees_10:,.2f}")
    with cols[6]:
        st.metric("Waiver % in Late Charges", "100%")
    with cols[7]:
        st.metric("Waiver in Principal", f"{principal_waiver_pct}%")

    # --- REPAYMENT PERIOD IN MONTHS --- #
    default_repayment_months = 1 # Default to 1 month
    if repayment_period == "1 month":
        default_repayment_months = 1
    elif repayment_period == "3 months":
        default_repayment_months = 3
    elif repayment_period == "< 2 years":
        default_repayment_months = 23 # Assuming 2 years max
    elif repayment_period == "2-5 years":
        default_repayment_months = 60 # Assuming 5 years max
    elif repayment_period == "> 5-7 years":
        default_repayment_months = 84 # Assuming 7 years max

    error_message_placeholder = st.empty()
    col1, col2, col3 = st.columns(3)
    
    with col1:
        repayment_period_months_user_input = st.number_input(
            "Enter Repayment Period in Months",
            min_value=1,
            max_value=None,
            value=default_repayment_months,
            step=1,
            key="repayment_period_months_input_cc"
        )

        repayment_period_months = repayment_period_months_user_input

        # Validate user input
        allowed_ranges = {
            "1 month": (1, 1),
            "3 months": (2, 3),
            "< 2 years": (4, 23),
            "2-5 years": (24, 60),
            "> 5-7 years": (61, 84)
        }

        min_months, max_months = allowed_ranges.get(repayment_period, (1, 1))
        if not (min_months <= repayment_period_months_user_input <= max_months):
            error_message_placeholder.error(f"Repayment month(s) must be between {min_months} and {max_months} months for the selected Repayment Period.")

    # --- OPERATING COST CALCULATION --- #
    if repayment_period_months == 1:
        # For a 1-month lump sum repayment, operating costs are set to zero
        operating_cost_principal_pos_default = 0.0
        operating_cost_principal_neg_default = 0.0
    else:
        operating_cost_principal_pos_default = (
            (0.05 / 12 * (principal_outstanding + projected_bank_fees_10)) * repayment_period_months
            if principal_outstanding > 0 else 0.0
        )
        operating_cost_principal_neg_default = (
            (0.05 / 12 * (principal_outstanding + projected_bank_fees_10)) * repayment_period_months
            if principal_outstanding < 0 else 0.0
        )

    # Update session state when repayment period changes
    if "last_repayment_months_cc" not in st.session_state:
        st.session_state.last_repayment_months_cc = repayment_period_months
        st.session_state.operating_cost_pos_value_cc = f"{float(operating_cost_principal_pos_default):.2f}"
        st.session_state.operating_cost_neg_value_cc = f"{float(operating_cost_principal_neg_default):.2f}"
    elif st.session_state.last_repayment_months_cc != repayment_period_months:
        st.session_state.last_repayment_months_cc = repayment_period_months
        st.session_state.operating_cost_pos_value_cc = f"{float(operating_cost_principal_pos_default):.2f}"
        st.session_state.operating_cost_neg_value_cc = f"{float(operating_cost_principal_neg_default):.2f}"

    with col2:
        operating_cost_principal_pos_str = st.text_input(
            "Operating cost (Principal > 0) @ 5.0p.a. x Fees paid by Bank",
            value=st.session_state.operating_cost_pos_value_cc,
            key="operating_cost_principal_pos_input_cc"
        )

        try:
            operating_cost_principal_pos = float(operating_cost_principal_pos_str)
            if operating_cost_principal_pos < 0:
                st.error("Operating cost (Principal > 0) cannot be negative.")
                operating_cost_principal_pos = 0.0
        except ValueError:
            st.error("Invalid input. Please enter a number.")
            operating_cost_principal_pos = 0.0

    with col3:
        operating_cost_principal_neg_str = st.text_input(
            "Operating cost (Principal < 0) @ 5.0p.a. x Fees paid by Bank",
            value=st.session_state.operating_cost_neg_value_cc,
            key="operating_cost_principal_neg_input_cc"
        )

        try:
            operating_cost_principal_neg = float(operating_cost_principal_neg_str)
            if operating_cost_principal_neg < 0:
                st.error("Operating cost (Principal < 0) cannot be negative.")
                operating_cost_principal_neg = 0.0
        except ValueError:
            st.error("Invalid input. Please enter a number.")
            operating_cost_principal_neg = 0.0
    
    # --- BANK SETTLEMENT MATRIX CALCULATION --- #
    bankFeeWaiverPercent = waivers['bankFeeWaiverPercent'] / 100
    interestWaiverPercent = waivers['interestWaiverPercent'] / 100
    principalWaiverPercent = principal_waiver_pct / 100

    # Formula from Excel:
    # Bank Settlement Matrix (Amount) = (AS*(1-AV)) + (AT*(1-AW)) + (AU*(1-AX)) + AY*((1-AZ)) + BA + BB
    bank_settlement_matrix_amount = (
        (projected_interest_60 * (1 - interestWaiverPercent)) +
        (projected_late_fee_30 * (1 - 1)) +  # (1-100%) is 0, so this term becomes 0
        (projected_bank_fees_10 * (1 - bankFeeWaiverPercent)) +
        (principal_outstanding * (1 - principalWaiverPercent)) +
        operating_cost_principal_pos +
        operating_cost_principal_neg
    )
    
    col_proposed_amount, col_bank_matrix, col_as_per_bank = st.columns(3)

    # --- PROPOSED SETTLEMENT AMOUNT --- #
    with col_proposed_amount:
        if "proposed_settlement_amount_text_cc" not in st.session_state:
            st.session_state.proposed_settlement_amount_text_cc = "0.00"

        proposed_settlement_amount_str = st.text_input(
            "Proposed Settlement Amount",
            key="proposed_settlement_amount_text_cc"
        )
        
        try:
            proposed_settlement_amount = float(proposed_settlement_amount_str)
            if proposed_settlement_amount < 0:
                st.error("Proposed Settlement Amount cannot be negative.")
                proposed_settlement_amount = 0.0  # Reset to 0 if invalid
        except ValueError:
            st.error("Invalid input for Proposed Settlement Amount. Please enter a number.")
            proposed_settlement_amount = 0.0  # Reset to 0 if invalid

    with col_bank_matrix:
        calculation_steps = (
            "--- Bank Settlement Matrix Breakdown ---\n\n"
            f"1. Projected Interest (60%):\n"
            f"   RM{projected_interest_60:,.2f} * (1 - {interestWaiverPercent*100:.0f}% Interest Waiver) "
            f"= RM{projected_interest_60 * (1 - interestWaiverPercent):,.2f}\n\n"
            
            f"2. Projected Late Fee (30%):\n"
            f"   RM{projected_late_fee_30:,.2f} * (1 - 100% Waiver) = RM0.00\n\n"
            
            f"3. Projected Bank Fees (10%):\n"
            f"   RM{projected_bank_fees_10:,.2f} * (1 - {bankFeeWaiverPercent*100:.0f}% Bank Fee Waiver) "
            f"= RM{projected_bank_fees_10 * (1 - bankFeeWaiverPercent):,.2f}\n\n"
            
            f"4. Principal Outstanding:\n"
            f"   RM{principal_outstanding:,.2f} * (1 - {principalWaiverPercent*100:.0f}% Waiver) "
            f"= RM{principal_outstanding * (1 - principalWaiverPercent):,.2f}\n\n"
            
            f"5. Operating Costs:\n"
            f"   - Principal > 0: RM{operating_cost_principal_pos:,.2f}\n"
            f"   - Principal < 0: RM{operating_cost_principal_neg:,.2f}\n\n"
        )

        st.metric(
            "Bank Settlement Matrix (Amount)",
            f"RM{bank_settlement_matrix_amount:,.2f}",
            help=calculation_steps
        )

    # --- EXPORT --- #
    if st.button("📄 Export to Excel", disabled=proposed_settlement_amount <= 0,
                 help="Enter a Proposed Settlement Amount to enable export."):
        export_dialog_cc(cif_data, {
            "write_off_date": latest_writeoff_date, "principal": principal_outstanding, "current_os": current_os_balance,
            "settlement_type": settlement_type, "proposed": proposed_settlement_amount, "months": repayment_period_months,
            "interest_pct": interestWaiverPercent, "fee_pct": bankFeeWaiverPercent, "principal_pct": principalWaiverPercent,
            "op_pos": operating_cost_principal_pos, "op_neg": operating_cost_principal_neg,
        })

    with col_as_per_bank:
        # --- BANK MATRIX & METRICS STYLING --- #
        as_per_bank_matrix = "N/A"
        if proposed_settlement_amount > 0:
            rounded_proposed_amount = round(proposed_settlement_amount, 2)
            rounded_bank_matrix_amount = round(bank_settlement_matrix_amount, 2)
            as_per_bank_matrix = "✅ YES" if rounded_proposed_amount >= rounded_bank_matrix_amount else "❌ NO"

        metric_placeholder = st.empty()
        metric_placeholder.metric("As Per Bank Matrix (Yes / No)", as_per_bank_matrix)

        if as_per_bank_matrix == "❌ NO":
            color = "rgba(231, 76, 60, 0.12)"  # subtle red
        elif as_per_bank_matrix == "✅ YES":
            color = "rgba(46, 204, 113, 0.12)"  # subtle green
        else:
            color = None

        if color:
            color_fade = color.replace('0.12', '0.18')
            st.markdown(
                f"""
                <style>
                @keyframes highlight-fade-subtle {{
                    0%   {{ background-color: {color}; }}
                    50%  {{ background-color: {color_fade}; }}
                    100% {{ background-color: {color}; }}
                }}

                div[data-testid="stMetric"] {{
                    border-radius: 12px;
                    animation: highlight-fade-subtle 2.5s ease-in-out infinite;
                    transition: all 0.3s ease-in-out;
                }}
                </style>
                """,
                unsafe_allow_html=True
            )