import calendar
import hmac
from datetime import date
from urllib.parse import quote

import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials

DEFAULT_RATE = 10.0

DEFAULT_ROOMS = [
    ("1",  "Tenant 1",  "919876543201", 3000, 1, 0),
    ("2",  "Tenant 2",  "919876543202", 3000, 1, 0),
    ("3",  "Tenant 3",  "919876543203", 3000, 1, 0),
    ("7",  "Tenant 7",  "919876543207", 2000, 1, 0),
    ("8",  "Tenant 8",  "919876543208", 2000, 1, 0),
    ("9",  "Tenant 9",  "919876543209", 2000, 1, 0),
    ("10", "Tenant 10", "919876543210", 2500, 1, 0),
    ("11", "Tenant 11", "919876543211", 2500, 1, 0),
    ("12", "Tenant 12", "919876543212", 2500, 1, 0),
    ("13", "Tenant 13", "919876543213", 2500, 1, 0),
]

ROOMS_COLS = [
    "room_id", "room_number", "tenant_name", "phone",
    "base_rent", "rent_due_day", "security_deposit",
]

PAYMENTS_COLS = [
    "payment_id", "room_id", "billing_month", "due_date", "rent_amount",
    "prev_reading", "curr_reading", "electricity_units", "rate_per_unit",
    "light_bill", "previous_due", "total_payable", "balance_due",
    "late_fee", "amount_paid", "payment_date", "tenant_name_snapshot",
]

HISTORY_COLS = [
    "history_id", "room_id", "tenant_name", "phone",
    "move_in_date", "move_out_date",
]

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

st.set_page_config(page_title="Navnath Bhavan", layout="wide")


# --- 1. PASSWORD / PIN LOCK ---
def check_password() -> bool:
    """Returns True if unlocked, or if no APP_PASSWORD secret is configured."""
    if st.session_state.get("authenticated", False):
        return True

    try:
        correct_pw = str(st.secrets.get("APP_PASSWORD", ""))
    except Exception:
        return True

    if not correct_pw:
        return True

    st.title("🏠 Navnath Bhavan")
    st.caption("Enter your PIN / password to unlock.")

    with st.form("login_form"):
        entered = st.text_input("Password / PIN", type="password")
        submit = st.form_submit_button("Unlock", use_container_width=True)

    if submit:
        if hmac.compare_digest(entered, correct_pw):
            st.session_state["authenticated"] = True
            st.rerun()
        else:
            st.error("Incorrect password/PIN. Please try again.")

    return False


if not check_password():
    st.stop()


# --- 2. MOBILE-FRIENDLY STYLING ---
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.2rem;
        padding-bottom: 2rem;
        padding-left: 0.9rem;
        padding-right: 0.9rem;
    }
    .stButton > button, .stLinkButton > a {
        width: 100% !important;
        min-height: 2.75rem !important;
        font-size: 0.95rem !important;
        font-weight: 600 !important;
        border-radius: 0.6rem !important;
        margin-top: 0.25rem !important;
        margin-bottom: 0.25rem !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
    }
    .stDownloadButton > button {
        width: 100% !important;
        min-height: 2.75rem !important;
        font-weight: 600 !important;
    }
    @media (max-width: 768px) {
        h1 { font-size: 1.45rem !important; }
        h2 { font-size: 1.2rem !important; }
        h3 { font-size: 1.05rem !important; }
        [data-testid="stMetricValue"] { font-size: 1.25rem !important; }
        .stTabs [data-baseweb="tab-list"] {
            gap: 0.35rem;
            overflow-x: auto;
            white-space: nowrap;
        }
        .stTabs [data-baseweb="tab"] {
            padding: 0.45rem 0.7rem !important;
            font-size: 0.85rem !important;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# --- 3. HELPER FUNCTIONS ---
def get_room_class(room_number: str, rooms_df: pd.DataFrame = None) -> str:
    try:
        n = int(str(room_number).strip())
    except Exception:
        return "Other"

    if n in (1, 2, 3):
        cls_name = "Class A"
    elif n in (7, 8, 9):
        cls_name = "Class B"
    elif n in (10, 11, 12,13):
        cls_name = "Class C"
    else:
        return "Other"

    # Fetch live rent amount from Google Sheet (rooms_df) if provided
    if rooms_df is not None and not rooms_df.empty and "base_rent" in rooms_df.columns:
        match = rooms_df[rooms_df["room_id"].astype(str).str.strip() == str(n)]
        if not match.empty:
            raw_rent = str(match.iloc[0]["base_rent"]).replace(",", "").strip()
            try:
                rent_val = float(raw_rent)
                return f"{cls_name} (₹{rent_val:,.0f})"
            except (ValueError, TypeError):
                pass

    return cls_name


def format_wa_phone(raw_phone: str) -> str:
    """Keeps digits only and auto-adds 91 if it's a 10-digit Indian mobile number."""
    digits = "".join(ch for ch in str(raw_phone) if ch.isdigit())
    if len(digits) == 10:
        return f"91{digits}"
    return digits
def get_safe_due_day(raw_value, year: int, month: int) -> int:
    last_day = calendar.monthrange(year, month)[1]
    val = int(float(raw_value)) if pd.notna(raw_value) and str(raw_value).strip() != "" else 1
    return max(1, min(val, last_day))


def get_financial_year(billing_month: str) -> str:
    """Converts 'YYYY-MM' into Indian Financial Year string like 'FY 2026-27' (Apr–Mar)."""
    yr, mo = map(int, str(billing_month).split("-")[:2])
    if mo >= 4:
        return f"FY {yr}-{str(yr + 1)[-2:]}"
    return f"FY {yr - 1}-{str(yr)[-2:]}"


def next_id(df: pd.DataFrame, col: str) -> int:
    if df.empty or col not in df.columns:
        return 1
    nums = pd.to_numeric(df[col], errors="coerce").dropna()
    return int(nums.max()) + 1 if not nums.empty else 1


# --- 4. GOOGLE SHEETS BACKEND -----
@st.cache_resource
def get_spreadsheet():
    if "gcp_service_account" not in st.secrets or "SHEET_ID" not in st.secrets:
        st.error(
            "Missing `SHEET_ID` or `[gcp_service_account]` in Streamlit Secrets. "
            "Open Manage app → Settings → Secrets and add them."
        )
        st.stop()

@st.cache_resource
def get_spreadsheet():
    if "gcp_service_account" not in st.secrets or "SHEET_ID" not in st.secrets:
        st.error(
            "Missing `SHEET_ID` or `[gcp_service_account]` in Streamlit Secrets. "
            "Open Manage app → Settings → Secrets and add them."
        )
        st.stop()

    creds_info = dict(st.secrets["gcp_service_account"])
    creds = Credentials.from_service_account_info(creds_info, scopes=SCOPES)
    client = gspread.authorize(creds)

    sheet_id = str(st.secrets["SHEET_ID"]).strip()
    try:
        return client.open_by_key(sheet_id)
    except Exception as e:
        st.error(f"Google API Error: {e}")
        st.write("Service account email:", st.secrets["gcp_service_account"].get("client_email"))
        st.write("SHEET_ID being used:", sheet_id)
        st.stop()  

def get_or_create_ws(sh, title: str, headers: list[str]):
    try:
        return sh.worksheet(title)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=title, rows=1000, cols=len(headers) + 2)
        ws.append_row(headers, value_input_option="USER_ENTERED")
        return ws


def read_sheet_df(ws, expected_cols: list[str]) -> pd.DataFrame:
    values = ws.get_all_values()
    if not values:
        ws.append_row(expected_cols, value_input_option="USER_ENTERED")
        return pd.DataFrame(columns=expected_cols)
    if len(values) == 1:
        return pd.DataFrame(columns=expected_cols)

    headers = [h.strip() for h in values[0]]
    rows = values[1:]
    df = pd.DataFrame(rows, columns=headers)
    for c in expected_cols:
        if c not in df.columns:
            df[c] = ""
    return df[expected_cols]


def overwrite_sheet_df(ws, df: pd.DataFrame, expected_cols: list[str]):
    out = df.copy()
    for c in expected_cols:
        if c not in out.columns:
            out[c] = ""
    out = out[expected_cols].fillna("")
    rows = [expected_cols] + out.astype(str).values.tolist()
    ws.clear()
    ws.update("A1", rows, value_input_option="USER_ENTERED")
    for k in list(st.session_state.keys()):
        if k.startswith(("prev_", "curr_", "due_", "paid_amt_")):
            del st.session_state[k]
    if "load_all_data_cached" in globals():
        load_all_data_cached.clear()

def cast_dataframes(rooms_raw: pd.DataFrame, pay_raw: pd.DataFrame, hist_raw: pd.DataFrame):
    rooms_df = rooms_raw.copy()
    for col in ["room_id", "rent_due_day"]:
        rooms_df[col] = pd.to_numeric(rooms_df[col], errors="coerce").fillna(1).astype(int)
    for col in ["base_rent", "security_deposit"]:
        rooms_df[col] = pd.to_numeric(rooms_df[col], errors="coerce").fillna(0.0)
    rooms_df["room_number"] = rooms_df["room_number"].astype(str).str.strip()
    rooms_df["tenant_name"] = rooms_df["tenant_name"].astype(str).str.strip()
    rooms_df["phone"] = rooms_df["phone"].astype(str).str.strip()
    rooms_df["_sort"] = pd.to_numeric(rooms_df["room_number"], errors="coerce").fillna(9999)
    rooms_df = rooms_df.sort_values("_sort").drop(columns=["_sort"]).reset_index(drop=True)

    pay_df = pay_raw.copy()
    for col in ["payment_id", "room_id"]:
        pay_df[col] = pd.to_numeric(pay_df[col], errors="coerce").fillna(0).astype(int)
    for col in [
        "rent_amount", "prev_reading", "curr_reading", "electricity_units",
        "rate_per_unit", "light_bill", "previous_due", "total_payable",
        "balance_due", "late_fee", "amount_paid",
    ]:
        pay_df[col] = pd.to_numeric(pay_df[col], errors="coerce").fillna(0.0)
    for col in ["billing_month", "due_date", "payment_date", "tenant_name_snapshot"]:
        pay_df[col] = pay_df[col].astype(str).str.strip()

    hist_df = hist_raw.copy()
    for col in ["history_id", "room_id"]:
        hist_df[col] = pd.to_numeric(hist_df[col], errors="coerce").fillna(0).astype(int)
    for col in ["tenant_name", "phone", "move_in_date", "move_out_date"]:
        hist_df[col] = hist_df[col].astype(str).str.strip()

    return rooms_df, pay_df, hist_df


def load_all_data():
    sh = get_spreadsheet()
    ws_rooms = get_or_create_ws(sh, "rooms", ROOMS_COLS)
    ws_pay = get_or_create_ws(sh, "payments", PAYMENTS_COLS)
    ws_hist = get_or_create_ws(sh, "tenant_history", HISTORY_COLS)

    rooms_raw = read_sheet_df(ws_rooms, ROOMS_COLS)
    pay_raw = read_sheet_df(ws_pay, PAYMENTS_COLS)
    hist_raw = read_sheet_df(ws_hist, HISTORY_COLS)

    # Seed default 10 rooms once if the Google Sheet is brand new & empty
    if rooms_raw.empty:
        seed_rows = [
            {
                "room_id": idx + 1,
                "room_number": r[0],
                "tenant_name": r[1],
                "phone": r[2],
                "base_rent": r[3],
                "rent_due_day": r[4],
                "security_deposit": r[5],
            }
            for idx, r in enumerate(DEFAULT_ROOMS)
        ]
        rooms_raw = pd.DataFrame(seed_rows)
        overwrite_sheet_df(ws_rooms, rooms_raw, ROOMS_COLS)

        today_str = str(date.today())
        hist_seed = [
            {
                "history_id": idx + 1,
                "room_id": idx + 1,
                "tenant_name": r[1],
                "phone": r[2],
                "move_in_date": today_str,
                "move_out_date": "",
            }
            for idx, r in enumerate(DEFAULT_ROOMS)
        ]
        hist_raw = pd.DataFrame(hist_seed)
        overwrite_sheet_df(ws_hist, hist_raw, HISTORY_COLS)

    rooms_df, pay_df, hist_df = cast_dataframes(rooms_raw, pay_raw, hist_raw)
    return ws_rooms, ws_pay, ws_hist, rooms_df, pay_df, hist_df


ws_rooms, ws_pay, ws_hist, rooms_df, pay_raw_df, hist_raw_df = load_all_data()

# Enrich payments with current room_number, tenant_name, phone
if not pay_raw_df.empty and not rooms_df.empty:
    payments_df = pay_raw_df.merge(
        rooms_df[["room_id", "room_number", "tenant_name", "phone"]].rename(
            columns={"tenant_name": "current_tenant_name"}
        ),
        on="room_id",
        how="left",
    )
    payments_df["tenant_name"] = payments_df.apply(
        lambda r: r["tenant_name_snapshot"] if str(r["tenant_name_snapshot"]).strip() else r["current_tenant_name"],
        axis=1,
    )
    payments_df["_rsort"] = pd.to_numeric(payments_df["room_number"], errors="coerce").fillna(9999)
    payments_df = (
        payments_df.sort_values(["billing_month", "due_date", "_rsort"], ascending=[False, False, True])
        .drop(columns=["_rsort"])
        .reset_index(drop=True)
    )
else:
    payments_df = pay_raw_df.copy()
    for extra in ["room_number", "current_tenant_name", "phone", "tenant_name"]:
        payments_df[extra] = pd.Series(dtype=str)

# Enrich tenant_history with room_number
if not hist_raw_df.empty and not rooms_df.empty:
    tenant_hist_df = hist_raw_df.merge(
        rooms_df[["room_id", "room_number"]],
        on="room_id",
        how="left",
    )
    tenant_hist_df["_rsort"] = pd.to_numeric(tenant_hist_df["room_number"], errors="coerce").fillna(9999)
    tenant_hist_df = (
        tenant_hist_df.sort_values(["_rsort", "move_in_date"], ascending=[True, False])
        .drop(columns=["_rsort"])
        .reset_index(drop=True)
    )
else:
    tenant_hist_df = hist_raw_df.copy()
    tenant_hist_df["room_number"] = pd.Series(dtype=str)

rooms_df["room_class"] = rooms_df["room_number"].apply(get_room_class)


# --- 5. APP TITLE & SIDEBAR ---
st.title("🏠 Navnath Bhavan")
today = date.today()

with st.sidebar:
    st.header("Billing Period")
    year_list = [2026, 2027, 2028, 2029, 2030]
    default_idx = year_list.index(today.year) if today.year in year_list else 0
    year_choice = st.selectbox("Year", year_list, index=default_idx)
    month_choice = st.selectbox(
        "Month",
        list(range(1, 13)),
        index=today.month - 1,
        format_func=lambda m: calendar.month_name[m],
    )
    selected_month = f"{year_choice}-{month_choice:02d}"
    st.caption(f"Viewing: **{calendar.month_name[month_choice]} {year_choice}**")

    st.divider()
    st.header("Backup & Controls")
    if st.button("🔄 Refresh from Google Sheet", use_container_width=True):
        for k in list(st.session_state.keys()):
            if k.startswith(("prev_", "curr_", "due_", "paid_amt_")):
                del st.session_state[k]
        load_all_data_cached.clear()
        st.rerun()

    st.download_button(
        label="💾 Backup Payments (CSV)",
        data=pay_raw_df.to_csv(index=False).encode("utf-8"),
        file_name=f"payments_backup_{today}.csv",
        mime="text/csv",
        use_container_width=True,
    )

    if st.button("🗑️ Clear All Payments", use_container_width=True):
        overwrite_sheet_df(ws_pay, pd.DataFrame(columns=PAYMENTS_COLS), PAYMENTS_COLS)
        st.success("All payment records cleared. Your rooms and tenant history are kept safe!")
        st.rerun()

    try:
        has_password = bool(st.secrets.get("APP_PASSWORD", ""))
    except Exception:
        has_password = False

    if has_password:
        st.divider()
        if st.button("🔒 Lock App", use_container_width=True):
            st.session_state["authenticated"] = False
            st.rerun()

    st.caption(f"Rate: ₹{DEFAULT_RATE:.0f}/unit | Synced live to Google Sheets.")

prev_m_str = f"{year_choice - 1}-12" if month_choice == 1 else f"{year_choice}-{month_choice - 1:02d}"

tab1, tab2, tab3, tab4 = st.tabs(
    [
        "📋 Monthly Tracker",
        "🔍 Room & Tenant History",
        "📊 Rent & Light Analysis",
        "✏️ Edit Rooms",
    ]
)

# --- TAB 1: SUMMARY + INSTANT METER READING SAVER + ROOM CARDS ---
with tab1:
    st.subheader(f"Billing & Payment Status — {calendar.month_name[month_choice]} {year_choice}")

    overdue_count = 0
    due_today_count = 0
    upcoming_count = 0
    paid_count = 0

    for _, r_row in rooms_df.iterrows():
        r_id = int(r_row["room_id"])
        rec_df = payments_df[
            (payments_df["room_id"] == r_id) & (payments_df["billing_month"] == selected_month)
        ]
        is_paid = (not rec_df.empty) and bool(str(rec_df.iloc[0]["payment_date"]).strip())
        if is_paid:
            paid_count += 1
        else:
            d_day = get_safe_due_day(r_row["rent_due_day"], year_choice, month_choice)
            d_obj = date(year_choice, month_choice, d_day)
            diff = (d_obj - today).days
            if diff < 0:
                overdue_count += 1
            elif diff == 0:
                due_today_count += 1
            else:
                upcoming_count += 1

    s1, s2, s3, s4 = st.columns(4)
    s1.metric("🔴 Overdue", overdue_count)
    s2.metric("🟠 Due Today", due_today_count)
    s3.metric("🟢 Upcoming", upcoming_count)
    s4.metric("✅ Paid / Logged", f"{paid_count} / {len(rooms_df)}")

     
    # --- QUICK METER READING ENTRY (EDITABLE LAST + CURRENT, SAVES DIRECTLY TO GOOGLE SHEET) ---
    with st.expander("⚡ Quick Meter Reading Entry (All Rooms at Once)", expanded=False):
        st.caption(
            "Edit **Last Reading** or **This Month Reading** for any room. "
            "Tap **Save All Readings & Light Bills** to store them immediately in your Google Sheet—even before rent is paid."
        )
        quick_rows = []
        for _, r_row in rooms_df.iterrows():
            q_rid = int(r_row["room_id"])
            cur_m_rec = pay_raw_df[
                (pay_raw_df["room_id"] == q_rid) & (pay_raw_df["billing_month"] == selected_month)
            ]
            if not cur_m_rec.empty:
                last_r = float(cur_m_rec.iloc[0]["prev_reading"])
                curr_r = float(cur_m_rec.iloc[0]["curr_reading"])
            else:
                prev_recs = pay_raw_df[
                    (pay_raw_df["room_id"] == q_rid) & (pay_raw_df["billing_month"] < selected_month)
                ].sort_values("billing_month", ascending=False)
                last_r = float(prev_recs.iloc[0]["curr_reading"]) if not prev_recs.empty else 0.0
                curr_r = float(st.session_state.get(f"curr_{q_rid}_{selected_month}", last_r))

            quick_rows.append({
                "room_id": q_rid,
                "Room": f"Room {r_row['room_number']}",
                "Tenant": r_row["tenant_name"],
                "Last Reading": last_r,
                "This Month Reading": curr_r,
            })

        def _to_float(val):
            try:
                return float(str(val).replace(",", "").strip())
            except (ValueError, TypeError):
                return 0.0

        quick_df = pd.DataFrame(quick_rows)
        edited_quick = st.data_editor(
            quick_df,
            hide_index=True,
            use_container_width=True,
            disabled=["room_id", "Room", "Tenant"],
            key=f"quick_editor_{selected_month}",
        )

        if not edited_quick.empty and {"This Month Reading", "Last Reading"}.issubset(edited_quick.columns):
            edited_quick["Last Reading"] = edited_quick["Last Reading"].apply(_to_float)
            edited_quick["This Month Reading"] = edited_quick["This Month Reading"].apply(_to_float)
            edited_quick["Units"] = (edited_quick["This Month Reading"] - edited_quick["Last Reading"]).clip(lower=0.0)
            edited_quick["Light Bill (₹)"] = edited_quick["Units"] * DEFAULT_RATE

            # Add Fixed Rent (only from 2027-01 onwards) and Prev Due / Advance
            if selected_month < "2027-01":
                edited_quick["Rent (₹)"] = 0.0
            else:
                rent_map = {
                    str(r["room_id"]): _to_float(r.get("base_rent", 0))
                    for _, r in rooms_df.iterrows()
                }
                edited_quick["Rent (₹)"] = edited_quick["room_id"].astype(str).map(rent_map).fillna(0.0)

            if "Prev Due / Adv (₹)" in edited_quick.columns:
                edited_quick["Prev Due / Adv (₹)"] = edited_quick["Prev Due / Adv (₹)"].apply(_to_float)
            else:
                prev_due_map = {}
                for _, r in rooms_df.iterrows():
                    rid_str = str(r["room_id"])
                    earlier = payments_df[
                        (payments_df["room_id"].astype(str) == rid_str)
                        & (payments_df["billing_month"].astype(str) < str(selected_month))
                    ]
                    if not earlier.empty:
                        prev_due_map[rid_str] = _to_float(earlier.sort_values("billing_month").iloc[-1]["balance_due"])
                    else:
                        prev_due_map[rid_str] = 0.0
                edited_quick["Prev Due / Adv (₹)"] = edited_quick["room_id"].astype(str).map(prev_due_map).fillna(0.0)

            edited_quick["Total to Take (₹)"] = (
                edited_quick["Rent (₹)"]
                + edited_quick["Light Bill (₹)"]
                + edited_quick["Prev Due / Adv (₹)"]
            ).clip(lower=0.0)

            display_cols = [
                "Room",
                "Tenant",
                "Last Reading",
                "This Month Reading",
                "Units",
                "Light Bill (₹)",
                "Rent (₹)",
                "Prev Due / Adv (₹)",
                "Total to Take (₹)",
            ]
            st.dataframe(
                edited_quick[display_cols],
                hide_index=True,
                use_container_width=True,
            )

            q_col1, q_col2 = st.columns(2)
            if q_col1.button("💾 Save All Readings & Light Bills", type="primary", use_container_width=True):
                updated_pay = pay_raw_df.copy()
                for _, q_row in edited_quick.iterrows():
                    q_rid = int(q_row["room_id"])
                    r_info = rooms_df[rooms_df["room_id"] == q_rid].iloc[0]
                    base_r = float(r_info["base_rent"])
                    p_read = float(q_row["Last Reading"])
                    c_read = float(q_row["This Month Reading"])
                    units_u = max(c_read - p_read, 0.0)
                    lb_amt = units_u * DEFAULT_RATE

                    st.session_state[f"prev_{q_rid}_{selected_month}"] = p_read
                    st.session_state[f"curr_{q_rid}_{selected_month}"] = c_read

                    mask = (updated_pay["room_id"] == q_rid) & (updated_pay["billing_month"] == selected_month)
                    if mask.any():
                        idx = updated_pay[mask].index[0]
                        prev_due_v = float(updated_pay.loc[idx, "previous_due"])
                        amt_paid_v = float(updated_pay.loc[idx, "amount_paid"])
                        tot_pay = max(base_r + lb_amt + prev_due_v, 0.0)
                        bal_due = tot_pay - amt_paid_v
                        updated_pay.loc[idx, [
                            "prev_reading", "curr_reading", "electricity_units",
                            "rate_per_unit", "light_bill", "total_payable", "balance_due",
                        ]] = [p_read, c_read, units_u, DEFAULT_RATE, lb_amt, tot_pay, bal_due]
                    else:
                        due_d = get_safe_due_day(r_info["rent_due_day"], year_choice, month_choice)
                        due_dt_str = f"{selected_month}-{due_d:02d}"
                        prev_m_rec = pay_raw_df[
                            (pay_raw_df["room_id"] == q_rid) & (pay_raw_df["billing_month"] == prev_m_str)
                        ]
                        auto_prev_d = float(prev_m_rec.iloc[0]["balance_due"]) if not prev_m_rec.empty else base_r
                        tot_pay = max(base_r + lb_amt + auto_prev_d, 0.0)
                        new_row = {
                            "payment_id": next_id(updated_pay, "payment_id"),
                            "room_id": q_rid,
                            "billing_month": selected_month,
                            "due_date": due_dt_str,
                            "rent_amount": base_r,
                            "prev_reading": p_read,
                            "curr_reading": c_read,
                            "electricity_units": units_u,
                            "rate_per_unit": DEFAULT_RATE,
                            "light_bill": lb_amt,
                            "previous_due": auto_prev_d,
                            "total_payable": tot_pay,
                            "balance_due": tot_pay,
                            "late_fee": 0.0,
                            "amount_paid": 0.0,
                            "payment_date": "",
                            "tenant_name_snapshot": r_info["tenant_name"],
                        }
                        updated_pay = pd.concat([updated_pay, pd.DataFrame([new_row])], ignore_index=True)

                overwrite_sheet_df(ws_pay, updated_pay, PAYMENTS_COLS)
                st.success("All meter readings & light bills saved to Google Sheets!")
                st.rerun()

            if q_col2.button("⚡ Apply to Room Cards Only", use_container_width=True):
                for _, q_row in edited_quick.iterrows():
                    q_rid = int(q_row["room_id"])
                    st.session_state[f"prev_{q_rid}_{selected_month}"] = float(q_row["Last Reading"])
                    st.session_state[f"curr_{q_rid}_{selected_month}"] = float(q_row["This Month Reading"])
                st.success("Readings applied to room cards below!")
                st.rerun()
        else:
            st.info("No room records found yet. Add rooms in the Edit Rooms tab.")

    st.caption(
        "Enter **This Month Reading** and **Amount Paid Today**. "
        "Positive balance adds to next month; negative balance (extra paid) subtracts as advance next month."
    )

    
# --- ROOM CARDS ---
    room_totals = []

    for _, room in rooms_df.iterrows():
        rid = int(room["room_id"])
        rno = room["room_number"]

        # Fixed Rent: ₹0 before 2027-01, live base_rent from 2027-01 onwards
        if selected_month < "2027-01":
            base_rent = 0.0
        else:
            base_rent = float(room["base_rent"])
            if base_rent == 0:
                prev_rent_recs = payments_df[
                    (payments_df["room_id"] == rid)
                    & (payments_df["billing_month"] >= "2027-01")
                    & (payments_df["billing_month"] < selected_month)
                    & (payments_df["rent_amount"].astype(float) > 0)
                ]
                if not prev_rent_recs.empty:
                    base_rent = float(prev_rent_recs.iloc[0]["rent_amount"])

        month_rec = payments_df[
            (payments_df["room_id"] == rid) & (payments_df["billing_month"] == selected_month)
        ]
        has_reading_row = not month_rec.empty
        is_paid = has_reading_row and bool(str(month_rec.iloc[0]["payment_date"]).strip())

        prev_recs = payments_df[
            (payments_df["room_id"] == rid) & (payments_df["billing_month"] < selected_month)
        ]
        auto_prev_reading = float(prev_recs.iloc[0]["curr_reading"]) if not prev_recs.empty else 0.0

        due_day = get_safe_due_day(room["rent_due_day"], year_choice, month_choice)
        due_date_obj = date(year_choice, month_choice, due_day)
        days_diff = (due_date_obj - today).days

        if is_paid:
            due_badge = f"📅 Due Date: **{due_date_obj.strftime('%d %b %Y')}**"
        elif days_diff < 0:
            due_badge = f"📅 Due: **{due_date_obj.strftime('%d %b %Y')}** (🔴 Overdue by **{abs(days_diff)} days**)"
        elif days_diff == 0:
            due_badge = f"📅 Due: **{due_date_obj.strftime('%d %b %Y')}** (🟠 **Due Today!**)"
        else:
            due_badge = f"📅 Due: **{due_date_obj.strftime('%d %b %Y')}** (🟢 Due in **{days_diff} days**)"

        with st.container(border=True):
            c1, c2, c3, c4, c5 = st.columns([2.1, 2.0, 2.6, 1.6, 1.7])

            c1.markdown(
                f"**Room {rno}** ({room['room_class']})\n\n"
                f"👤 {room['tenant_name']}\n\n"
                f"Fixed Rent: **₹{base_rent:,.0f}**\n\n"
                f"{due_badge}"
            )

            if is_paid:
                rec = month_rec.iloc[0]
                p_read = float(rec["prev_reading"])
                c_read = float(rec["curr_reading"])
                units_val = float(rec["electricity_units"])
                lb_val = float(rec["light_bill"])
                prev_due_val = float(rec["previous_due"])
                paid_val = float(rec["amount_paid"])
                bal_val = float(rec["balance_due"])

                c2.write(
                    f"Reading: **{p_read:.0f} → {c_read:.0f}**\n\n"
                    f"Used: **{units_val:.0f} units** (₹{lb_val:,.0f})"
                )
                prev_label = (
                    f"Advance -₹{abs(prev_due_val):,.0f}"
                    if prev_due_val < 0
                    else f"Prev Due ₹{prev_due_val:,.0f}"
                )
                bal_label = (
                    f"Advance Credit: ₹{abs(bal_val):,.0f}"
                    if bal_val < 0
                    else f"Balance: ₹{bal_val:,.0f}"
                )
                c3.markdown(
                    f"Rent ₹{base_rent:,.0f} + Light ₹{lb_val:,.0f} ({prev_label})\n\n"
                    f"Paid: **₹{paid_val:,.0f}** | **{bal_label}**"
                )
                if bal_val < 0:
                    c4.info(f"🔵 Advance\nExtra: ₹{abs(bal_val):,.0f}")
                elif bal_val == 0:
                    c4.success(f"✅ Fully Paid\n({rec['payment_date']})")
                else:
                    c4.warning(f"🟡 Partial\nLeft: ₹{bal_val:,.0f}")

                # SAFE UNDO: Keeps meter readings, units & light bill intact!
                if c5.button("Undo Payment", key=f"undo_{rid}_{selected_month}", use_container_width=True):
                    updated_pay = pay_raw_df.copy()
                    mask = updated_pay["payment_id"] == int(rec["payment_id"])
                    if mask.any():
                        idx = updated_pay[mask].index[0]
                        updated_pay.loc[idx, "amount_paid"] = 0.0
                        updated_pay.loc[idx, "payment_date"] = ""
                        updated_pay.loc[idx, "balance_due"] = float(updated_pay.loc[idx, "total_payable"])
                        overwrite_sheet_df(ws_pay, updated_pay, PAYMENTS_COLS)
                    st.info(f"Payment undone for Room {rno}. Meter readings & light bill are kept safe!")
                    st.rerun()

                room_totals.append({
                    "Room": rno,
                    "Tenant": room["tenant_name"],
                    "Rent (₹)": base_rent,
                    "Light Bill (₹)": lb_val,
                    "Prev Due / Adv (₹)": prev_due_val,
                    "Total to Take (₹)": base_rent + lb_val + prev_due_val,
                    "Amount Paid (₹)": paid_val,
                    "Balance Due (₹)": bal_val,
                })
            else:
                def _to_float(val):
                    try:
                        return float(str(val).replace(",", "").strip())
                    except (ValueError, TypeError):
                        return 0.0

                # 1. Auto-fetch latest balance_due from the most recent earlier month
                earlier_rows = payments_df[
                    (payments_df["room_id"].astype(str) == str(rid))
                    & (payments_df["billing_month"].astype(str) < str(selected_month))
                ].copy()
                if not earlier_rows.empty:
                    earlier_rows = earlier_rows.sort_values("billing_month")
                    carried_prev_due = _to_float(earlier_rows.iloc[-1]["balance_due"])
                else:
                    carried_prev_due = 0.0

                # 2. Set defaults from current row OR fall back to auto-carried values
                if has_reading_row:
                    rec = month_rec.iloc[0]
                    saved_prev = _to_float(rec["prev_reading"])
                    default_prev = saved_prev if saved_prev > 0 else float(auto_prev_reading)
                    default_curr = _to_float(rec["curr_reading"])
                    saved_prev_due = _to_float(rec["previous_due"])
                    auto_prev_due = saved_prev_due if saved_prev_due != 0 else carried_prev_due
                else:
                    default_prev = float(auto_prev_reading)
                    default_curr = float(default_prev)
                    auto_prev_due = carried_prev_due

                prev_input = c2.number_input(
                    "Last Month Reading",
                    min_value=0.0,
                    value=default_prev,
                    step=1.0,
                    key=f"prev_{rid}_{selected_month}",
                )
                curr_input = c2.number_input(
                    "This Month Reading",
                    min_value=0.0,
                    value=default_curr,
                    step=1.0,
                    key=f"curr_{rid}_{selected_month}",
                )
                prev_due_input = c2.number_input(
                    f"Prev Due / Advance ({prev_m_str}) ₹",
                    value=auto_prev_due,
                    step=100.0,
                    key=f"due_{rid}_{selected_month}",
                    help="Positive = unpaid due to add. Negative = extra advance paid to subtract.",
                )

                units_used = max(curr_input - prev_input, 0.0)
                light_bill_calc = units_used * DEFAULT_RATE
                total_payable = max(base_rent + light_bill_calc + prev_due_input, 0.0)

                amount_paid_input = c3.number_input(
                    "Amount Paid Today (₹)",
                    min_value=0.0,
                    value=float(total_payable),
                    step=100.0,
                    key=f"paid_amt_{rid}_{selected_month}",
                )
                balance_left = total_payable - amount_paid_input

                st.info(
                    f"💰 **Total to Take:** **₹{total_payable:,.0f}** "
                    f"*(Rent ₹{base_rent:,.0f} + Light ₹{light_bill_calc:,.0f} + Prev Due/Adv ₹{prev_due_input:,.0f})*  |  "
                    f"**Remaining Balance:** **₹{max(balance_left, 0.0):,.0f}**"
                )

                if curr_input < prev_input:
                    c3.error("⚠️ This month's reading cannot be less than last month's.")
                else:
                    if balance_left < 0:
                        bal_text = f"Advance / Credit to Next Month: **₹{abs(balance_left):,.0f}**"
                    elif balance_left == 0:
                        bal_text = "Remaining Balance: **₹0 (Settled)**"
                    else:
                        bal_text = f"Remaining Balance Due: **₹{balance_left:,.0f}**"

                    c3.markdown(
                        f"Units: **{units_used:.0f}** (Light: **₹{light_bill_calc:,.0f}**)\n\n"
                        f"**Total Payable: ₹{total_payable:,.0f}**\n\n"
                        f"{bal_text}"
                    )

                if has_reading_row:
                    c4.info("📝 Reading Saved\n⏳ Not Paid")
                else:
                    c4.warning("⏳ Not Paid")

                if c5.button(
                    "Save Payment",
                    type="primary",
                    disabled=(curr_input < prev_input),
                    key=f"pay_{rid}_{selected_month}",
                    use_container_width=True,
                ):
                    updated_pay = pay_raw_df.copy()
                    mask = (updated_pay["room_id"] == rid) & (updated_pay["billing_month"] == selected_month)
                    if mask.any():
                        idx = updated_pay[mask].index[0]
                        updated_pay.loc[idx, [
                            "prev_reading", "curr_reading", "electricity_units",
                            "rate_per_unit", "light_bill", "previous_due",
                            "total_payable", "balance_due", "amount_paid",
                            "payment_date", "tenant_name_snapshot",
                        ]] = [
                            prev_input, curr_input, units_used,
                            DEFAULT_RATE, light_bill_calc, prev_due_input,
                            total_payable, balance_left, amount_paid_input,
                            str(today), room["tenant_name"],
                        ]
                    else:
                        due_dt_str = f"{selected_month}-{due_day:02d}"
                        new_row = {
                            "payment_id": next_id(updated_pay, "payment_id"),
                            "room_id": rid,
                            "billing_month": selected_month,
                            "due_date": due_dt_str,
                            "rent_amount": base_rent,
                            "prev_reading": prev_input,
                            "curr_reading": curr_input,
                            "electricity_units": units_used,
                            "rate_per_unit": DEFAULT_RATE,
                            "light_bill": light_bill_calc,
                            "previous_due": prev_due_input,
                            "total_payable": total_payable,
                            "balance_due": balance_left,
                            "late_fee": 0.0,
                            "amount_paid": amount_paid_input,
                            "payment_date": str(today),
                            "tenant_name_snapshot": room["tenant_name"],
                        }
                        updated_pay = pd.concat([updated_pay, pd.DataFrame([new_row])], ignore_index=True)

                    overwrite_sheet_df(ws_pay, updated_pay, PAYMENTS_COLS)
                    st.success(f"Payment saved for Room {rno}!")
                    st.rerun()

                msg = (
                    f"Hi {room['tenant_name']}, for Room {rno} ({selected_month}), due {due_date_obj.strftime('%d %b %Y')}: "
                    f"Meter {prev_input:.0f} to {curr_input:.0f} ({units_used:.0f} units = ₹{light_bill_calc:,.0f}) "
                    f"+ Rent ₹{base_rent:,.0f} + Prev Due/Advance ₹{prev_due_input:,.0f} "
                    f"= Total ₹{total_payable:,.0f}. Please confirm once paid."
                )
                wa_link = f"https://wa.me/{format_wa_phone(room['phone'])}?text={quote(msg)}"
                c5.link_button("WhatsApp", wa_link, use_container_width=True)

                room_totals.append({
                    "Room": rno,
                    "Tenant": room["tenant_name"],
                    "Rent (₹)": base_rent,
                    "Light Bill (₹)": light_bill_calc,
                    "Prev Due / Adv (₹)": prev_due_input,
                    "Total to Take (₹)": total_payable,
                    "Amount Paid (₹)": amount_paid_input,
                    "Balance Due (₹)": balance_left,
                })

   
# --- TAB 2: PARTICULAR ROOM ANALYSIS & TENANT CHANGE HISTORY ---
with tab2:
    st.subheader("🔍 Particular Room Analysis & Tenant History")

    selected_room_id = st.selectbox(
        "Select Room Number",
        rooms_df["room_id"].tolist(),
        format_func=lambda rid: (
            f"Room {rooms_df.loc[rooms_df['room_id'] == rid, 'room_number'].values[0]} — "
            f"{rooms_df.loc[rooms_df['room_id'] == rid, 'tenant_name'].values[0]}"
        ),
    )
    sel_room = rooms_df[rooms_df["room_id"] == selected_room_id].iloc[0]
    sel_room_no = sel_room["room_number"]

    room_pay_df = payments_df[payments_df["room_id"] == selected_room_id].copy()
    room_ten_df = tenant_hist_df[tenant_hist_df["room_id"] == selected_room_id].copy()

    total_tenants_count = len(room_ten_df)
    changes_count = max(total_tenants_count - 1, 0)

    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Room Total Collected", f"₹{room_pay_df['amount_paid'].sum():,.0f}" if not room_pay_df.empty else "₹0")
    r2.metric("Total Light Bill", f"₹{room_pay_df['light_bill'].sum():,.0f}" if not room_pay_df.empty else "₹0")
    r3.metric("Total Units Used", f"{room_pay_df['electricity_units'].sum():,.0f}" if not room_pay_df.empty else "0")
    r4.metric("Tenant Changes", f"{changes_count} ({total_tenants_count} total)")

    st.markdown(f"### 👥 Tenant Timeline for Room {sel_room_no}")
    if not room_ten_df.empty:
        disp_ten = room_ten_df[["tenant_name", "phone", "move_in_date", "move_out_date"]].copy()
        disp_ten["move_out_date"] = disp_ten["move_out_date"].replace("", "Present (Current Tenant)")
        disp_ten.columns = ["Tenant Name", "Phone", "From Date", "To Date"]
        st.dataframe(disp_ten, use_container_width=True, hide_index=True)
    else:
        st.info("No tenant history recorded yet for this room.")

    st.markdown(f"### 📈 Room {sel_room_no} — Monthly Rent & Light Bill History")
    if not room_pay_df.empty:
        chart_room = room_pay_df.sort_values("billing_month").set_index("billing_month")
        st.bar_chart(chart_room[["rent_amount", "light_bill", "amount_paid"]])

        st.dataframe(
            room_pay_df[
                [
                    "billing_month", "tenant_name", "rent_amount", "prev_reading",
                    "curr_reading", "electricity_units", "light_bill", "previous_due",
                    "total_payable", "amount_paid", "balance_due", "payment_date",
                ]
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info(f"No payments recorded yet for Room {sel_room_no}.")

    st.divider()
    st.subheader("👤 Particular Tenant Payment History")
    all_tenant_names = sorted(
        set(tenant_hist_df["tenant_name"].replace("", pd.NA).dropna().tolist())
        | set(payments_df["tenant_name"].replace("", pd.NA).dropna().tolist())
    )
    if all_tenant_names:
        picked_tenant = st.selectbox("Select Tenant Name (Current or Past)", all_tenant_names)
        t_pay = payments_df[payments_df["tenant_name"] == picked_tenant].copy()
        t_stay = tenant_hist_df[tenant_hist_df["tenant_name"] == picked_tenant].copy()

        if not t_stay.empty:
            for _, row in t_stay.iterrows():
                end_txt = row["move_out_date"] if str(row["move_out_date"]).strip() else "Present"
                st.info(f"Room **{row['room_number']}** — Stay period: **{row['move_in_date']}** to **{end_txt}**")

        if not t_pay.empty:
            fully_paid_months = int((t_pay["balance_due"] <= 0).sum())
            partial_months = int((t_pay["balance_due"] > 0).sum())
            t1, t2, t3, t4 = st.columns(4)
            t1.metric("Months Logged", len(t_pay))
            t2.metric("Settled / Partial", f"{fully_paid_months} / {partial_months}")
            t3.metric("Total Paid by Tenant", f"₹{t_pay['amount_paid'].sum():,.0f}")
            t4.metric("Net Pending / Advance", f"₹{t_pay['balance_due'].sum():,.0f}")

            st.dataframe(
                t_pay[
                    [
                        "billing_month", "room_number", "rent_amount", "electricity_units",
                        "light_bill", "previous_due", "total_payable", "amount_paid",
                        "balance_due", "payment_date",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info(f"No payments recorded yet for **{picked_tenant}**.")


# --- TAB 3: RENT & LIGHT BILL ANALYSIS + INDIAN FINANCIAL YEAR (APR–MAR) ---
with tab3:
    st.subheader(f"📊 Rent & Light Bill Analysis — {calendar.month_name[month_choice]} {year_choice}")

    month_payments = payments_df[payments_df["billing_month"] == selected_month].copy()
    merged = rooms_df.merge(
        month_payments[
            [
                "room_id", "prev_reading", "curr_reading", "electricity_units",
                "light_bill", "previous_due", "total_payable", "amount_paid",
                "balance_due", "payment_date",
            ]
        ],
        on="room_id",
        how="left",
    )
    for col in [
        "prev_reading", "curr_reading", "electricity_units", "light_bill",
        "previous_due", "total_payable", "amount_paid", "balance_due",
    ]:
        merged[col] = pd.to_numeric(merged[col], errors="coerce").fillna(0.0)

    merged["payment_date"] = merged["payment_date"].fillna("").astype(str).str.strip()
    merged["is_logged"] = merged["payment_date"] != ""
    merged["status"] = merged.apply(
        lambda r: (
            "Not Paid"
            if not r["is_logged"]
            else (
                "Advance"
                if r["balance_due"] < 0
                else ("Fully Paid" if r["balance_due"] == 0 else "Partial")
            )
        ),
        axis=1,
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Rooms Paid", f"{int(merged['is_logged'].sum())} / {len(merged)}")
    k2.metric("Fixed Rent Expected", f"₹{merged['base_rent'].sum():,.0f}")
    k3.metric("Light Bill Billed", f"₹{merged['light_bill'].sum():,.0f}")
    k4.metric("Total Collected", f"₹{merged['amount_paid'].sum():,.0f}")

    st.markdown("### Class-wise Rent & Light Bill Breakdown")
    class_summary = (
        merged.groupby("room_class", as_index=False)
        .agg(
            Rooms=("room_number", "count"),
            Paid_Rooms=("is_logged", "sum"),
            Fixed_Rent_Expected=("base_rent", "sum"),
            Light_Bill_Units=("electricity_units", "sum"),
            Light_Bill_Amount=("light_bill", "sum"),
            Total_Collected=("amount_paid", "sum"),
            Remaining_Balance=("balance_due", "sum"),
        )
    )
    st.dataframe(class_summary, use_container_width=True, hide_index=True)
    st.bar_chart(
        class_summary.set_index("room_class")[["Fixed_Rent_Expected", "Light_Bill_Amount", "Total_Collected"]]
    )

    st.markdown(f"### Room-by-Room Sheet for {selected_month}")
    st.dataframe(
        merged[
            [
                "room_class", "room_number", "tenant_name", "base_rent",
                "prev_reading", "curr_reading", "electricity_units", "light_bill",
                "previous_due", "total_payable", "amount_paid", "balance_due",
                "status", "payment_date",
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )
    st.download_button(
        f"Download {selected_month} Report (CSV)",
        merged.to_csv(index=False).encode("utf-8"),
        file_name=f"rent_analysis_{selected_month}.csv",
        mime="text/csv",
        use_container_width=True,
    )

    st.divider()
    st.subheader("📅 Financial Year Rent vs. Light Bill History (Apr–Mar)")

    if not payments_df.empty:
        all_hist = payments_df.copy()
        all_hist["financial_year"] = all_hist["billing_month"].apply(get_financial_year)

        st.markdown("### Financial Year-wise Total Collection")
        fy_summary = (
            all_hist.groupby("financial_year", as_index=False)
            .agg(
                Total_Rent=("rent_amount", "sum"),
                Total_Light_Units=("electricity_units", "sum"),
                Total_Light_Bill=("light_bill", "sum"),
                Total_Collected=("amount_paid", "sum"),
                Net_Balance=("balance_due", "sum"),
            )
            .sort_values("financial_year")
        )
        st.dataframe(fy_summary, use_container_width=True, hide_index=True)

        current_fy = get_financial_year(selected_month)
        fy_list = sorted(all_hist["financial_year"].dropna().unique())
        default_fy_idx = fy_list.index(current_fy) if current_fy in fy_list else len(fy_list) - 1
        selected_fy = st.selectbox("Select Financial Year to View", fy_list, index=default_fy_idx)

        st.markdown(f"### Month-by-Month Rent vs. Light Bill ({selected_fy})")
        fy_df = all_hist[all_hist["financial_year"] == selected_fy]
        if not fy_df.empty:
            monthly_summary = (
                fy_df.groupby("billing_month", as_index=False)
                .agg(
                    Logged_Rooms=("payment_id", "count"),
                    Total_Rent=("rent_amount", "sum"),
                    Total_Light_Units=("electricity_units", "sum"),
                    Total_Light_Bill=("light_bill", "sum"),
                    Total_Collected=("amount_paid", "sum"),
                    Net_Balance=("balance_due", "sum"),
                )
                .sort_values("billing_month")
            )
            st.dataframe(monthly_summary, use_container_width=True, hide_index=True)
            st.bar_chart(
                monthly_summary.set_index("billing_month")[["Total_Rent", "Total_Light_Bill", "Total_Collected"]]
            )
        else:
            st.info(f"No payments recorded yet for {selected_fy}.")

        st.download_button(
            "Download ALL Financial Years History (CSV)",
            all_hist.to_csv(index=False).encode("utf-8"),
            file_name="all_fy_rent_history.csv",
            mime="text/csv",
            use_container_width=True,
        )
    else:
        st.info("Once you record payments, your Financial Year rent and light bill history will appear here.")
    st.divider()
    st.subheader(f"Grand Total Summary ({selected_month})")

    def _to_float_safe(val):
        try:
            return float(str(val).replace(",", "").strip())
        except (ValueError, TypeError):
            return 0.0

    sheet_month_df = payments_df[
        payments_df["billing_month"].astype(str) == str(selected_month)
    ].copy()

    if not sheet_month_df.empty:
        sheet_month_df["Rent (₹)"] = sheet_month_df["rent_amount"].apply(_to_float_safe)
        sheet_month_df["Light Bill (₹)"] = sheet_month_df["light_bill"].apply(_to_float_safe)
        sheet_month_df["Prev Balance (₹)"] = sheet_month_df["previous_due"].apply(_to_float_safe)
        sheet_month_df["Total Collection (₹)"] = (
            sheet_month_df["Rent (₹)"]
            + sheet_month_df["Prev Balance (₹)"]
            + sheet_month_df["Light Bill (₹)"]
        )
        sheet_month_df["Amount Paid (₹)"] = sheet_month_df["amount_paid"].apply(_to_float_safe)
        sheet_month_df["Remaining (₹)"] = sheet_month_df["balance_due"].apply(_to_float_safe)

        # Add Room number and Tenant name from rooms_df if available
        room_map = rooms_df.set_index(rooms_df["room_id"].astype(str))["room_number"].to_dict()
        sheet_month_df["Room"] = sheet_month_df["room_id"].astype(str).map(room_map).fillna(sheet_month_df["room_id"].astype(str))
        sheet_month_df["Tenant"] = sheet_month_df["tenant_name_snapshot"].astype(str)

        display_cols = [
            "Room",
            "Tenant",
            "Rent (₹)",
            "Prev Balance (₹)",
            "Light Bill (₹)",
            "Total Collection (₹)",
            "Amount Paid (₹)",
            "Remaining (₹)",
        ]
        st.dataframe(
            sheet_month_df[display_cols],
            hide_index=True,
            use_container_width=True,
        )

        total_rent = sheet_month_df["Rent (₹)"].sum()
        total_light = sheet_month_df["Light Bill (₹)"].sum()
        total_prev_due = sheet_month_df["Prev Balance (₹)"].sum()
        total_to_collect = sheet_month_df["Total Collection (₹)"].sum()
        total_paid = sheet_month_df["Amount Paid (₹)"].sum()
        total_balance = sheet_month_df["Remaining (₹)"].sum()

        m1, m2, m3, m4, m5, m6 = st.columns(6)
        m1.metric("Fixed Rent", f"₹{total_rent:,.0f}")
        m2.metric("Prev Balance", f"₹{total_prev_due:,.0f}")
        m3.metric("Light Bill", f"₹{total_light:,.0f}")
        m4.metric("Total Collection", f"₹{total_to_collect:,.0f}")
        m5.metric("Already Paid", f"₹{total_paid:,.0f}")
        m6.metric("Remaining", f"₹{total_balance:,.0f}")
    else:
        st.info(f"No saved sheet records found for {selected_month} yet.")

# --- TAB 4: EDIT, ADD & DELETE ROOMS ---
with tab4:
    st.subheader("✏️ Edit Rooms & Record Tenant Changes")
    st.caption(
        "If you change a **Tenant Name**, the app automatically records the old tenant's **move-out date** "
        "and logs the new tenant's **move-in date** inside Tenant History."
    )
    with st.form("edit_room_form"):
        edit_id = st.selectbox(
            "Choose Room to Update",
            rooms_df["room_id"].tolist(),
            format_func=lambda rid: (
                f"Room {rooms_df.loc[rooms_df['room_id'] == rid, 'room_number'].values[0]}"
            ),
        )
        curr = rooms_df[rooms_df["room_id"] == edit_id].iloc[0]
        new_room_no = st.text_input("Room Number", value=str(curr["room_number"]))
        new_name = st.text_input("Tenant Name", value=curr["tenant_name"])
        new_phone = st.text_input("Phone (with 91 country code)", value=str(curr["phone"]))
        move_date = st.date_input("Effective / Move-in Date (used if tenant changed)", value=today)
        new_rent = st.number_input("Fixed Rent (₹)", min_value=0.0, value=float(curr["base_rent"]), step=100.0)
        safe_due = max(1, min(int(float(curr["rent_due_day"])), 30))
        new_due = st.number_input("Rent Due Day (1–30)", min_value=1, max_value=30, value=safe_due)
        new_dep = st.number_input("Security Deposit (₹)", min_value=0.0, value=float(curr["security_deposit"]), step=500.0)
        save_room = st.form_submit_button("Update Room Details", use_container_width=True)

        if save_room:
            old_name = str(curr["tenant_name"]).strip()
            cleaned_new_name = new_name.strip()
            cleaned_phone = new_phone.strip()

            updated_rooms = rooms_df[ROOMS_COLS].copy()
            r_mask = updated_rooms["room_id"] == int(edit_id)
            if r_mask.any():
                r_idx = updated_rooms[r_mask].index[0]
                updated_rooms.loc[r_idx, [
                    "room_number", "tenant_name", "phone",
                    "base_rent", "rent_due_day", "security_deposit",
                ]] = [
                    new_room_no.strip(), cleaned_new_name, cleaned_phone,
                    new_rent, int(new_due), new_dep,
                ]
            overwrite_sheet_df(ws_rooms, updated_rooms, ROOMS_COLS)

            if cleaned_new_name and cleaned_new_name.lower() != old_name.lower():
                updated_hist = hist_raw_df.copy()
                h_mask = (updated_hist["room_id"] == int(edit_id)) & (updated_hist["move_out_date"] == "")
                updated_hist.loc[h_mask, "move_out_date"] = str(move_date)
                new_h = {
                    "history_id": next_id(updated_hist, "history_id"),
                    "room_id": int(edit_id),
                    "tenant_name": cleaned_new_name,
                    "phone": cleaned_phone,
                    "move_in_date": str(move_date),
                    "move_out_date": "",
                }
                updated_hist = pd.concat([updated_hist, pd.DataFrame([new_h])], ignore_index=True)
                overwrite_sheet_df(ws_hist, updated_hist, HISTORY_COLS)

            st.success(f"Room {new_room_no} updated in Google Sheets!")
            st.rerun()

    st.divider()
    st.subheader("➕ Add New Room / Tenant")
    with st.form("add_room_form", clear_on_submit=True):
        a1, a2 = st.columns(2)
        add_room_no = a1.text_input("New Room Number (e.g. 14)")
        add_name = a2.text_input("Tenant Name")
        add_phone = a1.text_input("Phone (with 91 country code)", value="91")
        add_move_date = a2.date_input("Move-in Date", value=today)
        add_rent = a1.number_input("Fixed Rent (₹)", min_value=0.0, value=2500.0, step=100.0)
        add_due = a2.number_input("Rent Due Day (1–30)", min_value=1, max_value=30, value=1)
        add_dep = st.number_input("Security Deposit (₹)", min_value=0.0, value=0.0, step=500.0)

        submit_add = st.form_submit_button("➕ Add Room & Tenant", type="primary", use_container_width=True)
        if submit_add:
            if not add_room_no.strip() or not add_name.strip():
                st.error("Please enter both a Room Number and a Tenant Name.")
            elif add_room_no.strip() in rooms_df["room_number"].astype(str).tolist():
                st.error(f"Room {add_room_no} already exists. Use Update Room Details above instead.")
            else:
                new_rid = next_id(rooms_df, "room_id")
                updated_rooms = pd.concat(
                    [
                        rooms_df[ROOMS_COLS],
                        pd.DataFrame([{
                            "room_id": new_rid,
                            "room_number": add_room_no.strip(),
                            "tenant_name": add_name.strip(),
                            "phone": add_phone.strip(),
                            "base_rent": add_rent,
                            "rent_due_day": int(add_due),
                            "security_deposit": add_dep,
                        }]),
                    ],
                    ignore_index=True,
                )
                overwrite_sheet_df(ws_rooms, updated_rooms, ROOMS_COLS)

                updated_hist = pd.concat(
                    [
                        hist_raw_df,
                        pd.DataFrame([{
                            "history_id": next_id(hist_raw_df, "history_id"),
                            "room_id": new_rid,
                            "tenant_name": add_name.strip(),
                            "phone": add_phone.strip(),
                            "move_in_date": str(add_move_date),
                            "move_out_date": "",
                        }]),
                    ],
                    ignore_index=True,
                )
                overwrite_sheet_df(ws_hist, updated_hist, HISTORY_COLS)
                st.success(f"Room {add_room_no} ({add_name}) added to Google Sheets!")
                st.rerun()

    st.divider()
    st.subheader("🗑️ Delete / Remove Tenant or Room")
    st.caption("Choose whether to **mark the room Vacant** (keeps payment history safe) or **permanently delete** the room.")

    del_id = st.selectbox(
        "Select Room",
        rooms_df["room_id"].tolist(),
        format_func=lambda rid: (
            f"Room {rooms_df.loc[rooms_df['room_id'] == rid, 'room_number'].values[0]} — "
            f"{rooms_df.loc[rooms_df['room_id'] == rid, 'tenant_name'].values[0]}"
        ),
        key="del_room_select",
    )
    del_room_no = rooms_df.loc[rooms_df["room_id"] == del_id, "room_number"].values[0]
    move_out_dt = st.date_input("Move-out Date (for history)", value=today, key="del_move_out")

    d1, d2 = st.columns(2)
    if d1.button("🚪 Remove Tenant (Mark Vacant)", use_container_width=True):
        updated_hist = hist_raw_df.copy()
        h_mask = (updated_hist["room_id"] == int(del_id)) & (updated_hist["move_out_date"] == "")
        updated_hist.loc[h_mask, "move_out_date"] = str(move_out_dt)
        overwrite_sheet_df(ws_hist, updated_hist, HISTORY_COLS)

        updated_rooms = rooms_df[ROOMS_COLS].copy()
        r_mask = updated_rooms["room_id"] == int(del_id)
        updated_rooms.loc[r_mask, ["tenant_name", "phone"]] = ["Vacant", ""]
        overwrite_sheet_df(ws_rooms, updated_rooms, ROOMS_COLS)

        st.success(f"Room {del_room_no} marked Vacant. Past history is saved!")
        st.rerun()

    if d2.button("🗑️ Delete Room Permanently", use_container_width=True):
        overwrite_sheet_df(ws_pay, pay_raw_df[pay_raw_df["room_id"] != int(del_id)], PAYMENTS_COLS)
        overwrite_sheet_df(ws_hist, hist_raw_df[hist_raw_df["room_id"] != int(del_id)], HISTORY_COLS)
        overwrite_sheet_df(ws_rooms, rooms_df[ROOMS_COLS][rooms_df["room_id"] != int(del_id)], ROOMS_COLS)
        st.warning(f"Room {del_room_no} and its records were permanently deleted.")
        st.rerun()