"""Shared by the tabs of the lab."""
import pandas as pd
import streamlit as st

SIGNED = st.column_config.NumberColumn(format="%+.1f")


def _table(rows, config=None, height=None):
    kw = {"height": height} if height else {}
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config=config or {}, **kw)
