import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

DEFAULT_ROOMS = [
    (1, "1", "Vacant", "", 3000, 1, 0),
    (2, "2", "Vacant", "", 3000, 1, 0),
    (3, "3", "Vacant", "", 3000, 1, 0),
    (4, "7", "Vacant", "", 2000, 1, 0),
    (5, "8", "Vacant", "", 2000, 1, 0),
    (6, "9", "Vacant", "", 2000, 1, 0),
    (7, "10", "Vacant", "", 2500, 1, 0),
    (8, "11", "Vacant", "", 2500, 1, 0),
    (9, "12", "Vacant", "", 2500, 1, 0),
    (10, "13", "Vacant", "", 2500, 1, 0),
]


@st.cache_resource
def get_spreadsheet():
    creds = Credentials.from_service_account_info(
        dict(st.secrets["gcp_service_account"]), scopes=SCOPES
    )
    client = gspread.authorize(creds)
    return client.open_by_key(st.secrets["SHEET_ID"])


def load_table(tab_name: str, expected_cols: list) -> pd.DataFrame:
    ws = get_spreadsheet().worksheet(tab_name)
    records = ws.get_all_records()
    if not records:
        return pd.DataFrame(columns=expected_cols)
    return pd.DataFrame(records)


def save_table(tab_name: str, df: pd.DataFrame):
    ws = get_spreadsheet().worksheet(tab_name)
    ws.clear()
    rows = [df.columns.tolist()] + df.fillna("").astype(str).values.tolist()
    ws.update("A1", rows)


def ensure_default_rooms():
    cols = ["room_id", "room_number", "tenant_name", "phone", "base_rent", "rent_due_day", "security_deposit"]
    df = load_table("rooms", cols)
    if df.empty:
        seed_df = pd.DataFrame(DEFAULT_ROOMS, columns=cols)
        save_table("rooms", seed_df)