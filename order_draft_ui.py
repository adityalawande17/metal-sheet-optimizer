"""Review a model-generated order before using it in the planner."""

import os

import pandas as pd
import streamlit as st

from src.jobs import Part, Stock
from src.order_draft import DEMO_ORDER, PART_FIELDS, STOCK_FIELDS, STOCK_LABELS
from src.order_draft import confirm_draft, request_draft


def _text(value: object) -> str:
    return "" if value is None else str(value)


def render_draft(profile: Stock) -> tuple[int, list[Part], Stock] | None:
    st.subheader("Describe your order")
    description = st.text_area("Order description", placeholder=DEMO_ORDER, max_chars=8000)
    st.caption("Drafting sends this description to OpenAI. Use sample or approved order text.")
    configured = bool(os.environ.get("OPENAI_API_KEY"))
    if not configured:
        st.info("Set OPENAI_API_KEY before starting Streamlit to enable drafting. CSV entry is available.")
    if st.button("Draft order", disabled=not configured):
        st.session_state.pop("order-draft", None)
        st.session_state.pop("approved-draft", None)
        try:
            with st.spinner("Reading the order"):
                draft = request_draft(description)
            version = st.session_state.get("draft-version", 0) + 1
            st.session_state["draft-version"] = version
            st.session_state["order-draft"] = (description, version, draft)
        except ValueError as error:
            st.error(str(error))

    saved = st.session_state.get("order-draft")
    if saved is None or saved[0] != description:
        return None
    _, version, draft = saved
    for question in draft["questions"]:
        st.warning(question)
    st.caption("Review the dimensions in millimetres. Fill any blanks before confirming. "
               "Use 0 for fixed orientation or 0|90 to allow a quarter turn.")
    original = [{field: _text(part.get(field)) for field in PART_FIELDS} for part in draft["parts"]]
    if not original:
        original = [dict.fromkeys(PART_FIELDS, "")]
    with st.form(f"confirm-order-{version}"):
        table = st.data_editor(pd.DataFrame(original), num_rows="dynamic", hide_index=True,
                               key=f"draft-parts-{version}")
        fields = st.columns(len(STOCK_FIELDS))
        stock = {field: column.text_input(STOCK_LABELS[field], _text(draft["stock"].get(field)),
                                          key=f"draft-{field}-{version}")
                 for column, field in zip(fields, STOCK_FIELDS, strict=True)}
        submitted = st.form_submit_button("Confirm reviewed order")
    if submitted:
        st.session_state.pop("approved-draft", None)
        try:
            parts, confirmed = confirm_draft(table.fillna("").to_dict("records"), stock, profile)
            revision = st.session_state.get("confirmed-revision", 0) + 1
            st.session_state["confirmed-revision"] = revision
            st.session_state["approved-draft"] = (revision, parts, confirmed)
        except ValueError as error:
            st.error(str(error))
            return None
    approved = st.session_state.get("approved-draft")
    if approved:
        st.success("Order confirmed. Run the comparison from the sidebar.")
    return approved
