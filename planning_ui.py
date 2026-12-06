"""Additional planner workflows for the current confirmed order."""

from dataclasses import replace
from decimal import Decimal, InvalidOperation
from io import StringIO

import streamlit as st

from src.drawing import sheet_svg
from src.jobs import Part, Stock, grid_length, parse_parts
from src.optimizer import Candidate, Comparison, pack_around_lock
from src.placement_csv import millimetres, write_placements
from src.planning import StockOption, compare_batch, compare_stock, find_offcut, try_offcut


def show_plan(candidate: Candidate, stock: Stock, key: str) -> None:
    status = "Complete" if candidate.validation.complete else "Incomplete"
    st.caption(f"{status} · {len(candidate.layout.placements)} copies · "
               f"{candidate.sheets_used} sheets · {candidate.name}")
    sheets = sorted({p.sheet for p in candidate.layout.placements})
    if sheets:
        sheet = st.selectbox("Sheet", sheets, key=f"{key}-sheet")
        st.image(sheet_svg(stock, candidate.layout.placements, sheet), width="stretch")
    if candidate.validation.missing:
        st.text("Unplaced copies · " + ", ".join(p.copy_id for p in candidate.validation.missing))
    stream = StringIO()
    write_placements(stream, candidate.layout.placements)
    st.download_button("Download placements", stream.getvalue(), f"{key}.csv", "text/csv",
                       key=f"{key}-download", on_click="ignore")


def stock_alternatives(parts: list[Part], stock: Stock) -> None:
    with st.form("stock-options"):
        left, right = st.columns(2)
        first_price = left.text_input("Current stock price per sheet", "20.00")
        alt_price = right.text_input("Alternative price per sheet", "25.00")
        alt_width = left.text_input("Alternative width (mm)", millimetres(stock.width + 2000))
        alt_height = right.text_input("Alternative height (mm)", millimetres(stock.height))
        count = st.number_input("Alternative sheets available", min_value=0,
                                value=stock.available_sheets)
        submitted = st.form_submit_button("Compare stock costs")
    context = (parts, stock)
    if submitted:
        st.session_state.pop("stock-options-result", None)
        try:
            alternative = replace(stock, stock_id="Alternative", available_sheets=count,
                                  width=grid_length(alt_width, "Alternative width"),
                                  height=grid_length(alt_height, "Alternative height"))
            choices = [StockOption(stock, Decimal(first_price)),
                       StockOption(alternative, Decimal(alt_price))]
            st.session_state["stock-options-result"] = (context, compare_stock(parts, choices))
        except (ValueError, InvalidOperation) as error:
            st.error(str(error) if isinstance(error, ValueError) else "Enter a numeric sheet price.")
    saved = st.session_state.get("stock-options-result")
    if saved and saved[0] == context:
        results = saved[1]
        st.dataframe([{"Stock": item.option.stock.stock_id,
                       "Size (mm)": f"{millimetres(item.option.stock.width)} × "
                                    f"{millimetres(item.option.stock.height)}",
                       "Complete": item.candidate.validation.complete,
                       "Sheets used": item.candidate.sheets_used,
                       "Unused area (mm²)": item.unused_area_mm2,
                       "Total stock cost": format(item.cost, "f") if item.cost is not None else "—"}
                      for item in results], hide_index=True)
        complete = [item for item in results if item.cost is not None]
        if complete:
            cheapest = min(item.cost for item in complete)
            names = ", ".join(item.option.stock.stock_id for item in complete if item.cost == cheapest)
            st.success(f"Lowest cost among complete results · {names} at {cheapest}")


def batch_orders(parts: list[Part], stock: Stock) -> None:
    upload = st.file_uploader("Second order CSV", type=["csv"], key="batch-file")
    same = st.checkbox("Both orders use the current material and cutting rules")
    context = (parts, stock, upload.file_id if upload is not None else None)
    if st.button("Compare separate and combined runs", disabled=upload is None or not same):
        st.session_state.pop("batch-result", None)
        try:
            second = parse_parts(StringIO(upload.getvalue().decode("utf-8-sig"), newline=""),
                                 upload.name)
            st.session_state["batch-result"] = (context, compare_batch(parts, second, stock))
        except (ValueError, OSError) as error:
            st.error(str(error))
    saved = st.session_state.get("batch-result")
    if not (same and saved and saved[0] == context):
        return
    result = saved[1]
    for label, candidate in (("Order A", result.separate_a), ("Order B", result.separate_b)):
        status = "complete" if candidate.validation.complete else "incomplete"
        st.text(f"{label} · {candidate.sheets_used} sheets · {status}")
    separate = result.separate_a.sheets_used + result.separate_b.sheets_used
    if separate > stock.available_sheets:
        st.info("The separate runs together exceed the available stock.")
    if result.sheets_saved is not None:
        st.metric("Sheets saved by combining", result.sheets_saved)
    st.subheader("Combined layout")
    show_plan(result.combined, stock, "combined")


def placement_lock(parts: list[Part], stock: Stock, comparison: Comparison) -> None:
    if not stock.available_sheets:
        st.info("Add stock before locking a placement.")
        return
    part = st.selectbox("Copy to lock", parts, format_func=lambda item: item.copy_id)
    with st.form("lock"):
        sheet = st.number_input("Lock to sheet", min_value=1, max_value=stock.available_sheets)
        left, right = st.columns(2)
        x = left.text_input("Lower-left X (mm)", millimetres(stock.margin))
        y = right.text_input("Lower-left Y (mm)", millimetres(stock.margin))
        angle = st.selectbox("Lock rotation", part.angles, format_func=lambda value: f"{value}°")
        submitted = st.form_submit_button("Pack around locked copy")
    context = (parts, stock, part)
    if submitted:
        st.session_state.pop("lock-result", None)
        try:
            candidate = pack_around_lock(parts, stock, part, sheet,
                                         grid_length(x, "X coordinate", allow_zero=True),
                                         grid_length(y, "Y coordinate", allow_zero=True), angle)
            st.session_state["lock-result"] = (context, candidate)
        except ValueError as error:
            st.error(str(error))
    saved = st.session_state.get("lock-result")
    if saved and saved[0] == context:
        candidate = saved[1]
        pinned = candidate.layout.placements[0]
        st.text(f"{part.copy_id} locked on sheet {pinned.sheet} at "
                f"({millimetres(pinned.x)}, {millimetres(pinned.y)}) mm, {pinned.angle}°")
        if candidate.validation.complete and comparison.best.validation.complete:
            st.metric("Sheets with lock", candidate.sheets_used,
                      delta=candidate.sheets_used - comparison.best.sheets_used,
                      delta_color="inverse")
        show_plan(candidate, stock, "locked")


def offcuts(parts: list[Part], stock: Stock, comparison: Comparison) -> None:
    inventory = st.session_state.setdefault("offcut-inventory", {})
    used = st.session_state.setdefault("used-offcuts", set())
    st.caption("Save one recoverable edge strip per source sheet. The inventory lasts for this browser session.")
    source = st.selectbox("Source layout", ["Optimized result", "Baseline"])
    candidate = comparison.best if source == "Optimized result" else comparison.baseline
    sheets = sorted({p.sheet for p in candidate.layout.placements})
    if sheets and candidate.validation.complete:
        reference = st.text_input("Source job reference")
        sheet = st.selectbox("Source sheet", sheets)
        identifier = f"{reference.strip()} / sheet {sheet}"
        offcut = find_offcut(stock, candidate, sheet, identifier)
        if offcut:
            st.text(f"Recoverable strip candidate · {millimetres(offcut.width)} × "
                    f"{millimetres(offcut.height)} mm, starting at "
                    f"({millimetres(offcut.region.left)}, {millimetres(offcut.region.bottom)}) mm")
            if st.button("Confirm and save available offcut", disabled=not reference.strip()):
                if identifier in inventory or identifier in used:
                    st.error("This source sheet has already supplied an offcut.")
                else:
                    inventory[identifier] = offcut
                    st.success("Offcut saved for a later order.")
        else:
            st.info("There is no usable rectangular edge strip on this sheet.")
    compatible = [item for item in inventory.values()
                  if (item.grade, item.thickness) == (stock.grade, stock.thickness)]
    st.subheader("Try an offcut on the current order")
    if not compatible:
        st.info("No saved offcuts match this material grade and thickness.")
        return
    selected = st.selectbox("Available offcuts", compatible, format_func=lambda item: item.identifier)
    context = (parts, stock, selected)
    if st.button("Try saved offcut"):
        st.session_state.pop("offcut-trial", None)
        try:
            st.session_state["offcut-trial"] = (context, try_offcut(parts, stock, selected))
        except ValueError as error:
            st.error(str(error))
    saved = st.session_state.get("offcut-trial")
    if saved and saved[0] == context:
        result = saved[1]
        placed = len(result.partial.layout.placements)
        fresh = result.remaining.sheets_used if result.remaining is not None else 0
        status = "complete" if result.complete else "incomplete"
        st.text(f"{placed} copies on offcut · {fresh} fresh sheets · {status}")
        if result.fresh_sheets_saved is not None:
            st.metric("Fresh sheets saved", result.fresh_sheets_saved)
        if placed:
            with st.expander("Offcut placements", expanded=True):
                show_plan(result.partial, result.offcut_stock, "offcut")
        if result.remaining is not None:
            with st.expander("Fresh stock placements"):
                show_plan(result.remaining, stock, "offcut-remainder")
        if st.button("Mark offcut used", disabled=not (result.complete and placed)):
            inventory.pop(selected.identifier)
            used.add(selected.identifier)
            del st.session_state["offcut-trial"]
            st.rerun()


def render_planning_tools(parts: list[Part], stock: Stock, comparison: Comparison) -> None:
    st.divider()
    st.header("Planning tools")
    choice = st.radio("Planner task", ["Stock costs", "Offcuts", "Batch orders", "Lock a placement"],
                      horizontal=True)
    if choice == "Stock costs":
        stock_alternatives(parts, stock)
    elif choice == "Offcuts":
        offcuts(parts, stock, comparison)
    elif choice == "Batch orders":
        batch_orders(parts, stock)
    else:
        placement_lock(parts, stock, comparison)
