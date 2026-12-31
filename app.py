import calendar
import hmac
import json
import os
import sqlite3
from datetime import date
from urllib.parse import quote
import pandas as pd
import streamlit as st

DB_FILE = "rent_data.db"
ROOMS_JSON = "rooms_config.json"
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

st.set_page_config(page_title="Room Rent & Light Bill Manager", layout="wide")

# --- MOBILE-FRIENDLY STYLING (CLEAR, TAPPABLE BUTTONS & COMPACT PADDING) --
def check_password():
    """Locks the app with a PIN/password if APP_PASSWORD is set in st.secrets."""
    try:
        app_password = st.secrets.get("APP_PASSWORD", "")
    except Exception:
        app_password = ""

    if not app_password:
        return True

    if st.session_state.get("authenticated", False):
        return True

    st.title("🔒 Room Rent & Light Bill Manager")
    entered = st.text_input("Enter PIN / Password to unlock", type="password")
    if st.button("Unlock", use_container_width=True):
        if entered == app_password:
            st.session_state["authenticated"] = True
            st.rerun()
        else:
            st.error("Incorrect PIN / Password.")
    return False

if not check_password():
    st.stop()
    markdown(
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


def check_password():
    """Returns True if unlocked, or if no APP_PASSWORD secret is configured."""
    if st.session_state.get("authenticated", False):
        return True

    try:
        correct_pw = str(st.secrets.get("APP_PASSWORD", ""))
    except Exception:
        # No secrets.toml file found — allow access without crashing
        return True

    if not correct_pw:
        return True

    st.title("🔒 Room Rent & Light Bill Manager")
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


def get_conn():
    return sqlite3.connect(DB_FILE)


def get_room_class(room_number: str) -> str:
    n = int(room_number)
    if n in (1, 2, 3):
        return "Class A (₹3,000)"
    elif n in (7, 8, 9):
        return "Class B (₹2,000)"
    elif n in (10, 11, 12, 13):
        return "Class C (₹2,500)"
    return "Other"


def get_safe_due_day(raw_value, year: int, month: int) -> int:
    last_day = calendar.monthrange(year, month)[1]
    val = int(float(raw_value)) if pd.notna(raw_value) else 1
    return max(1, min(val, last_day))


def save_rooms_to_json(conn):
    rows = conn.execute(
        """SELECT room_number, tenant_name, phone, base_rent, rent_due_day, security_deposit
           FROM rooms
           ORDER BY CAST(room_number AS INTEGER)"""
    ).fetchall()
    data = [
        {
            "room_number": r[0],
            "tenant_name": r[1],
            "phone": r[2],
            "base_rent": r[3],
            "rent_due_day": r[4],
            "security_deposit": r[5],
        }
        for r in rows
    ]
    with open(ROOMS_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_initial_rooms():
    if os.path.exists(ROOMS_JSON):
        with open(ROOMS_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [
            (
                str(d["room_number"]),
                d["tenant_name"],
                str(d["phone"]),
                float(d["base_rent"]),
                max(1, min(int(d["rent_due_day"]), 30)),
                float(d["security_deposit"]),
            )
            for d in data
        ]
    return DEFAULT_ROOMS


def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS rooms (
            room_id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_number TEXT UNIQUE NOT NULL,
            tenant_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            base_rent REAL NOT NULL,
            rent_due_day INTEGER NOT NULL,
            security_deposit REAL DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id INTEGER NOT NULL,
            billing_month TEXT NOT NULL,
            due_date TEXT NOT NULL,
            rent_amount REAL NOT NULL,
            prev_reading REAL DEFAULT 0,
            curr_reading REAL DEFAULT 0,
            electricity_units REAL DEFAULT 0,
            rate_per_unit REAL DEFAULT 10.0,
            light_bill REAL DEFAULT 0,
            previous_due REAL DEFAULT 0,
            total_payable REAL DEFAULT 0,
            balance_due REAL DEFAULT 0,
            late_fee REAL DEFAULT 0,
            amount_paid REAL DEFAULT 0,
            payment_date TEXT,
            tenant_name_snapshot TEXT,
            FOREIGN KEY (room_id) REFERENCES rooms(room_id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tenant_history (
            history_id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id INTEGER NOT NULL,
            tenant_name TEXT NOT NULL,
            phone TEXT,
            move_in_date TEXT NOT NULL,
            move_out_date TEXT,
            FOREIGN KEY (room_id) REFERENCES rooms(room_id)
        )
    """)
def get_financial_year(billing_month: str) -> str:
    """Converts 'YYYY-MM' into Indian Financial Year string like 'FY 2026-27'."""
    year, month = map(int, str(billing_month).split("-")[:2])
    
    if month >= 4:
        return f"FY {year}-{str(year + 1)[-2:]}"
    else:
        return f"FY {year - 1}-{str(year)[-2:]}"


    # Safely upgrade older rent_data.db files without losing data
    existing_cols = [row[1] for row in cur.execute("PRAGMA table_info(payments)").fetchall()]
    if "light_bill" not in existing_cols:
        cur.execute("ALTER TABLE payments ADD COLUMN light_bill REAL DEFAULT 0")
        cur.execute("UPDATE payments SET light_bill = electricity_units * rate_per_unit")
    if "prev_reading" not in existing_cols:
        cur.execute("ALTER TABLE payments ADD COLUMN prev_reading REAL DEFAULT 0")
    if "curr_reading" not in existing_cols:
        cur.execute("ALTER TABLE payments ADD COLUMN curr_reading REAL DEFAULT 0")
    if "previous_due" not in existing_cols:
        cur.execute("ALTER TABLE payments ADD COLUMN previous_due REAL DEFAULT 0")
    if "total_payable" not in existing_cols:
        cur.execute("ALTER TABLE payments ADD COLUMN total_payable REAL DEFAULT 0")
        cur.execute("UPDATE payments SET total_payable = amount_paid")
    if "balance_due" not in existing_cols:
        cur.execute("ALTER TABLE payments ADD COLUMN balance_due REAL DEFAULT 0")
    if "tenant_name_snapshot" not in existing_cols:
        cur.execute("ALTER TABLE payments ADD COLUMN tenant_name_snapshot TEXT")

    cur.execute("SELECT COUNT(*) FROM rooms")
    if cur.fetchone()[0] == 0:
        cur.executemany(
            """INSERT INTO rooms
               (room_number, tenant_name, phone, base_rent, rent_due_day, security_deposit)
               VALUES (?, ?, ?, ?, ?, ?)""",
            load_initial_rooms(),
        )
        conn.commit()
        save_rooms_to_json(conn)

    # Seed tenant_history for any existing rooms that don't have an active record yet
    today_str = str(date.today())
    rooms_rows = cur.execute("SELECT room_id, tenant_name, phone FROM rooms").fetchall()
    for r_id, t_name, t_phone in rooms_rows:
        cur.execute(
            "SELECT COUNT(*) FROM tenant_history WHERE room_id = ?", (r_id,)
        )
        if cur.fetchone()[0] == 0:
            cur.execute(
                """INSERT INTO tenant_history (room_id, tenant_name, phone, move_in_date, move_out_date)
                   VALUES (?, ?, ?, ?, NULL)""",
                (r_id, t_name, t_phone, today_str),
            )

    conn.commit()
    conn.close()


init_db()
st.title("🏠 Room Rent & Light Bill Manager")

today = date.today()

# --- SIDEBAR: YEAR/MONTH DROPDOWN + ONE-CLICK DB BACKUP ---
with st.sidebar:
    st.header("Billing Period")
    year_list = [2026, 2027, 2028, 2029, 2030]
    default_index = year_list.index(today.year) if today.year in year_list else 0
    year_choice = st.selectbox(
        "Year",
        year_list,
        index=default_index,
    )
    month_choice = st.selectbox(
        "Month",
        list(range(1, 13)),
        index=today.month - 1,
        format_func=lambda m: calendar.month_name[m],
    )
    selected_month = f"{year_choice}-{month_choice:02d}"
    st.caption(f"Viewing: **{calendar.month_name[month_choice]} {year_choice}**")
    selected_month = f"{year_choice}-{month_choice:02d}"
    

    st.divider()
    st.header("Backup & Controls")
    if os.path.exists(DB_FILE):
        with open(DB_FILE, "rb") as db_f:
            st.download_button(
                label="💾 Backup Database (rent_data.db)",
                data=db_f.read(),
                file_name=f"rent_data_backup_{today}.db",
                mime="application/octet-stream",
                use_container_width=True,
            )

    if st.button("🗑️ Clear All Payments", use_container_width=True):
        conn = get_conn()
        conn.execute("DELETE FROM payments")
        conn.commit()
        conn.close()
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

    st.caption(f"Rate: ₹{DEFAULT_RATE:.0f}/unit | Room edits sync to `{ROOMS_JSON}`.")

tab1, tab2, tab3, tab4 = st.tabs(
    [
        "📋 Monthly Tracker",
        "🔍 Room & Tenant History",
        "📊 Rent & Light Analysis",
        "✏️ Edit Rooms",
    ]
)

conn = get_conn()
rooms_df = pd.read_sql("SELECT * FROM rooms ORDER BY CAST(room_number AS INTEGER)", conn)
payments_df = pd.read_sql(
    """SELECT p.*, r.room_number, r.tenant_name AS current_tenant_name, r.phone
       FROM payments p
       JOIN rooms r ON p.room_id = r.room_id
       ORDER BY p.billing_month DESC, p.due_date DESC, CAST(r.room_number AS INTEGER)""",
    conn,
)
tenant_hist_df = pd.read_sql(
    """SELECT h.*, r.room_number
       FROM tenant_history h
       JOIN rooms r ON h.room_id = r.room_id
       ORDER BY CAST(r.room_number AS INTEGER), h.move_in_date DESC""",
    conn,
)
conn.close()

# Use the saved snapshot tenant name for past payments so old records keep the right tenant's name
if not payments_df.empty:
    payments_df["tenant_name"] = payments_df["tenant_name_snapshot"].fillna(
        payments_df["current_tenant_name"]
    )
else:
    payments_df["tenant_name"] = pd.Series(dtype=str)

rooms_df["room_class"] = rooms_df["room_number"].apply(get_room_class)

if month_choice == 1:
    prev_m_str = f"{year_choice - 1}-12"
else:
    prev_m_str = f"{year_choice}-{month_choice - 1:02d}"

# --- TAB 1: DUE DATE SUMMARY + QUICK READING TABLE + ROOM CARDS ---
with tab1:
    st.subheader(f"Billing & Payment Status — {calendar.month_name[month_choice]} {year_choice}")

    # Pre-calculate due date summary for the top bar
    overdue_count = 0
    due_today_count = 0
    upcoming_count = 0
    logged_count = 0

    for _, r_row in rooms_df.iterrows():
        r_id = int(r_row["room_id"])
        rec_exists = not payments_df[
            (payments_df["room_id"] == r_id) & (payments_df["billing_month"] == selected_month)
        ].empty
        if rec_exists:
            logged_count += 1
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
    s4.metric("✅ Paid / Logged", f"{logged_count} / {len(rooms_df)}")

    # --- QUICK METER READING ENTRY TABLE (ALL 10 ROOMS AT ONCE) ---
    with st.expander("⚡ Quick Meter Reading Entry (All 10 Rooms at Once)", expanded=False):
        st.caption("Type only **This Month Reading** for each room, then tap **Apply These Readings** to fill all cards below.")
        quick_rows = []
        for _, r_row in rooms_df.iterrows():
            q_rid = int(r_row["room_id"])
            prev_recs = payments_df[
                (payments_df["room_id"] == q_rid) & (payments_df["billing_month"] < selected_month)
            ]
            last_r = float(prev_recs.iloc[0]["curr_reading"]) if not prev_recs.empty else 0.0
            saved_curr = float(st.session_state.get(f"curr_{q_rid}_{selected_month}", last_r))
            quick_rows.append({
                "room_id": q_rid,
                "Room": f"Room {r_row['room_number']}",
                "Tenant": r_row["tenant_name"],
                "Last Reading": last_r,
                "This Month Reading": saved_curr,
            })

        quick_df = pd.DataFrame(quick_rows)
        edited_quick = st.data_editor(
            quick_df,
            hide_index=True,
            use_container_width=True,
            disabled=["room_id", "Room", "Tenant", "Last Reading"],
            key=f"quick_editor_{selected_month}",
        )

        # Live preview of units & light bill
        edited_quick["Units"] = (edited_quick["This Month Reading"] - edited_quick["Last Reading"]).clip(lower=0)
        edited_quick["Light Bill (₹)"] = edited_quick["Units"] * DEFAULT_RATE
        st.dataframe(
            edited_quick[["Room", "Last Reading", "This Month Reading", "Units", "Light Bill (₹)"]],
            hide_index=True,
            use_container_width=True,
        )

        if st.button("⚡ Apply These Readings to Room Cards Below", use_container_width=True):
            for _, q_row in edited_quick.iterrows():
                q_rid = int(q_row["room_id"])
                st.session_state[f"prev_{q_rid}_{selected_month}"] = float(q_row["Last Reading"])
                st.session_state[f"curr_{q_rid}_{selected_month}"] = float(q_row["This Month Reading"])
            st.success("Readings applied! Now just tap **Save Payment** on each room as tenants pay.")
            st.rerun()

    st.caption(
        "Enter **This Month Reading** and **Amount Paid Today**. "
        "Positive balance adds to next month; negative balance (extra paid) subtracts as advance next month."
    )

    for _, room in rooms_df.iterrows():
        rid = int(room["room_id"])
        rno = room["room_number"]
        base_rent = float(room["base_rent"])

        month_rec = payments_df[
            (payments_df["room_id"] == rid) & (payments_df["billing_month"] == selected_month)
        ]
        is_logged = not month_rec.empty

        prev_recs = payments_df[
            (payments_df["room_id"] == rid) & (payments_df["billing_month"] < selected_month)
        ]
        auto_prev_reading = float(prev_recs.iloc[0]["curr_reading"]) if not prev_recs.empty else 0.0

        due_day = get_safe_due_day(room["rent_due_day"], year_choice, month_choice)
        due_date_obj = date(year_choice, month_choice, due_day)
        days_diff = (due_date_obj - today).days

        if is_logged:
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

            if is_logged:
                rec = month_rec.iloc[0]
                p_read = float(rec["prev_reading"])
                c_read = float(rec["curr_reading"])
                units_val = float(rec["electricity_units"])
                lb_val = float(rec["light_bill"])
                prev_due_val = float(rec["previous_due"]) if pd.notna(rec["previous_due"]) else 0.0
                paid_val = float(rec["amount_paid"])
                bal_val = float(rec["balance_due"]) if pd.notna(rec["balance_due"]) else 0.0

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

                if c5.button("Undo / Edit", key=f"undo_{rid}_{selected_month}", use_container_width=True):
                    conn = get_conn()
                    conn.execute("DELETE FROM payments WHERE payment_id=?", (int(rec["payment_id"]),))
                    conn.commit()
                    conn.close()
                    st.rerun()
            else:
                prev_month_rec = payments_df[
                    (payments_df["room_id"] == rid) & (payments_df["billing_month"] == prev_m_str)
                ]
                if prev_month_rec.empty:
                    auto_prev_due = base_rent
                else:
                    auto_prev_due = float(prev_month_rec.iloc[0]["balance_due"])

                prev_input = c2.number_input(
                    "Last Month Reading",
                    min_value=0.0,
                    value=auto_prev_reading,
                    step=1.0,
                    key=f"prev_{rid}_{selected_month}",
                )
                curr_input = c2.number_input(
                    "This Month Reading",
                    min_value=0.0,
                    value=auto_prev_reading,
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

                c4.warning("⏳ Not Paid")

                if c5.button(
                    "Save Payment",
                    type="primary",
                    disabled=(curr_input < prev_input),
                    key=f"pay_{rid}_{selected_month}",
                    use_container_width=True,
                ):
                    due_dt_str = f"{selected_month}-{due_day:02d}"
                    conn = get_conn()
                    conn.execute(
                        """INSERT INTO payments
                        (room_id, billing_month, due_date, rent_amount, prev_reading, curr_reading,
                         electricity_units, rate_per_unit, light_bill, previous_due, total_payable,
                         balance_due, late_fee, amount_paid, payment_date, tenant_name_snapshot)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            rid,
                            selected_month,
                            due_dt_str,
                            base_rent,
                            prev_input,
                            curr_input,
                            units_used,
                            DEFAULT_RATE,
                            light_bill_calc,
                            prev_due_input,
                            total_payable,
                            balance_left,
                            0.0,
                            amount_paid_input,
                            str(today),
                            room["tenant_name"],
                        ),
                    )
                    conn.commit()
                    conn.close()
                    st.rerun()

                msg = (
                    f"Hi {room['tenant_name']}, for Room {rno} ({selected_month}), due {due_date_obj.strftime('%d %b %Y')}: "
                    f"Meter {prev_input:.0f} to {curr_input:.0f} ({units_used:.0f} units = ₹{light_bill_calc:,.0f}) "
                    f"+ Rent ₹{base_rent:,.0f} + Prev Due/Advance ₹{prev_due_input:,.0f} "
                    f"= Total ₹{total_payable:,.0f}. Please confirm once paid."
                )
                wa_link = f"https://wa.me/{room['phone']}?text={quote(msg)}"
                c5.link_button("WhatsApp", wa_link, use_container_width=True)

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
        disp_ten["move_out_date"] = disp_ten["move_out_date"].fillna("Present (Current Tenant)")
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
                    "billing_month",
                    "tenant_name",
                    "rent_amount",
                    "prev_reading",
                    "curr_reading",
                    "electricity_units",
                    "light_bill",
                    "previous_due",
                    "total_payable",
                    "amount_paid",
                    "balance_due",
                    "payment_date",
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
        set(tenant_hist_df["tenant_name"].dropna().tolist())
        | set(payments_df["tenant_name"].dropna().tolist())
    )
    if all_tenant_names:
        picked_tenant = st.selectbox("Select Tenant Name (Current or Past)", all_tenant_names)
        t_pay = payments_df[payments_df["tenant_name"] == picked_tenant].copy()
        t_stay = tenant_hist_df[tenant_hist_df["tenant_name"] == picked_tenant].copy()

        if not t_stay.empty:
            for _, row in t_stay.iterrows():
                end_txt = row["move_out_date"] if pd.notna(row["move_out_date"]) else "Present"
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
                        "billing_month",
                        "room_number",
                        "rent_amount",
                        "electricity_units",
                        "light_bill",
                        "previous_due",
                        "total_payable",
                        "amount_paid",
                        "balance_due",
                        "payment_date",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info(f"No payments recorded yet for **{picked_tenant}**.")

# --- TAB 3: RENT & LIGHT BILL ANALYSIS + CLASS BREAKDOWN + MULTI-YEAR ---
with tab3:
    st.subheader(f"📊 Rent & Light Bill Analysis — {calendar.month_name[month_choice]} {year_choice}")

    month_payments = payments_df[payments_df["billing_month"] == selected_month].copy()
    merged = rooms_df.merge(
        month_payments[
            [
                "room_id",
                "prev_reading",
                "curr_reading",
                "electricity_units",
                "light_bill",
                "previous_due",
                "total_payable",
                "amount_paid",
                "balance_due",
                "payment_date",
            ]
        ],
        on="room_id",
        how="left",
    )
    for col in [
        "prev_reading",
        "curr_reading",
        "electricity_units",
        "light_bill",
        "previous_due",
        "total_payable",
        "amount_paid",
        "balance_due",
    ]:
        merged[col] = merged[col].fillna(0.0)

    merged["is_logged"] = merged["payment_date"].notna()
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
    k1.metric("Rooms Logged", f"{int(merged['is_logged'].sum())} / {len(merged)}")
    k2.metric("Fixed Rent Expected", f"₹{merged['base_rent'].sum():,.0f}")
    k3.metric("Light Bill Billed", f"₹{merged['light_bill'].sum():,.0f}")
    k4.metric("Total Collected", f"₹{merged['amount_paid'].sum():,.0f}")

    st.markdown("### Class-wise Rent & Light Bill Breakdown")
    class_summary = (
        merged.groupby("room_class", as_index=False)
        .agg(
            Rooms=("room_number", "count"),
            Logged_Rooms=("is_logged", "sum"),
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
                "room_class",
                "room_number",
                "tenant_name",
                "base_rent",
                "prev_reading",
                "curr_reading",
                "electricity_units",
                "light_bill",
                "previous_due",
                "total_payable",
                "amount_paid",
                "balance_due",
                "status",
                "payment_date",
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

    def get_financial_year(billing_month: str) -> str:
        yr, mo = map(int, str(billing_month).split("-")[:2])
        if mo >= 4:
            return f"FY {yr}-{str(yr + 1)[-2:]}"
        return f"FY {yr - 1}-{str(yr)[-2:]}"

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
        default_idx = fy_list.index(current_fy) if current_fy in fy_list else len(fy_list) - 1
        selected_fy = st.selectbox("Select Financial Year to View", fy_list, index=default_idx)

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

# --- TAB 4: EDIT ROOMS (AUTOMATICALLY LOGS TENANT CHANGES) ---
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
        new_rent = st.number_input(
            "Fixed Rent (₹)", min_value=0.0, value=float(curr["base_rent"]), step=100.0
        )
        safe_due = max(1, min(int(float(curr["rent_due_day"])), 30))
        new_due = st.number_input(
            "Rent Due Day (1–30)", min_value=1, max_value=30, value=safe_due
        )
        new_dep = st.number_input(
            "Security Deposit (₹)", min_value=0.0, value=float(curr["security_deposit"]), step=500.0
        )
        save_room = st.form_submit_button("Update Room Details", use_container_width=True)

        if save_room:
            old_name = str(curr["tenant_name"]).strip()
            cleaned_new_name = new_name.strip()
            cleaned_phone = new_phone.strip()
            conn = get_conn()
            cur = conn.cursor()

            if cleaned_new_name and cleaned_new_name.lower() != old_name.lower():
                cur.execute(
                    """UPDATE tenant_history
                       SET move_out_date = ?
                       WHERE room_id = ? AND move_out_date IS NULL""",
                    (str(move_date), int(edit_id)),
                )
                cur.execute(
                    """INSERT INTO tenant_history (room_id, tenant_name, phone, move_in_date, move_out_date)
                       VALUES (?, ?, ?, ?, NULL)""",
                    (int(edit_id), cleaned_new_name, cleaned_phone, str(move_date)),
                )

            cur.execute(
                """UPDATE rooms
                   SET room_number=?, tenant_name=?, phone=?, base_rent=?, rent_due_day=?, security_deposit=?
                   WHERE room_id=?""",
                (
                    new_room_no.strip(),
                    cleaned_new_name,
                    cleaned_phone,
                    new_rent,
                    int(new_due),
                    new_dep,
                    int(edit_id),
                ),
            )
            conn.commit()
            save_rooms_to_json(conn)
            conn.close()
            st.success(f"Room {new_room_no} updated!")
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
            else:
                conn = get_conn()
                cur = conn.cursor()
                try:
                    cur.execute(
                        """INSERT INTO rooms (room_number, tenant_name, phone, base_rent, rent_due_day, security_deposit)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (add_room_no.strip(), add_name.strip(), add_phone.strip(), add_rent, int(add_due), add_dep),
                    )
                    new_rid = cur.lastrowid
                    cur.execute(
                        """INSERT INTO tenant_history (room_id, tenant_name, phone, move_in_date, move_out_date)
                           VALUES (?, ?, ?, ?, NULL)""",
                        (new_rid, add_name.strip(), add_phone.strip(), str(add_move_date)),
                    )
                    conn.commit()
                    save_rooms_to_json(conn)
                    st.success(f"Room {add_room_no} ({add_name}) added!")
                    st.rerun()
                except sqlite3.IntegrityError:
                    st.error(f"Room {add_room_no} already exists. Use Update Room Details above instead.")
                finally:
                    conn.close()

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
        conn = get_conn()
        cur = conn.cursor()
        cur.execute(
            """UPDATE tenant_history
               SET move_out_date = ?
               WHERE room_id = ? AND move_out_date IS NULL""",
            (str(move_out_dt), int(del_id)),
        )
        cur.execute(
            """UPDATE rooms
               SET tenant_name = 'Vacant', phone = ''
               WHERE room_id = ?""",
            (int(del_id),),
        )
        conn.commit()
        save_rooms_to_json(conn)
        conn.close()
        st.success(f"Room {del_room_no} marked Vacant. Past history is saved!")
        st.rerun()

    if d2.button("🗑️ Delete Room Permanently", use_container_width=True):
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("DELETE FROM payments WHERE room_id = ?", (int(del_id),))
        cur.execute("DELETE FROM tenant_history WHERE room_id = ?", (int(del_id),))
        cur.execute("DELETE FROM rooms WHERE room_id = ?", (int(del_id),))
        conn.commit()
        save_rooms_to_json(conn)
        conn.close()
        st.warning(f"Room {del_room_no} and its records were permanently deleted.")
        st.rerun()