"""Analytics Lab on its own: study a dynasty possession by possession.

    python -m streamlit run app/analytics_lab.py

The pages are in app/lab, the numbers in basketball_sim/analytics.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app.lab.page import show  # noqa: E402

st.set_page_config(page_title="CBB Analytics Lab", layout="wide")
st.title("Analytics Lab")
st.caption("Import a dynasty and see which possessions, lineups and opponents work for it.")
show()
