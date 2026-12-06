"""Interactive comparison of rectangular sheet layouts."""

from dataclasses import replace
from io import StringIO
from pathlib import Path
from time import perf_counter

import streamlit as st
from dotenv import load_dotenv
from streamlit.typing import UploadedFile

from order_draft_ui import render_draft
from planning_ui import render_planning_tools
from src.drawing import sheet_svg
from src.jobs import Part, Stock, grid_length, load_parts, load_stock, parse_parts
from src.metrics import utilization_percent
from src.optimizer import Candidate, compare_layouts
from src.placement_csv import millimetres, write_placements
from src.planning import explain_unplaced


EXAMPLES = Path(__file__).resolve().parent / "examples"


def read_order(upload: UploadedFile | None) -> tuple[str, list[Part]]:
    if upload is None:
        return "four_blanks.csv", load_parts(EXAMPLES / "four_blanks.csv")
    content = upload.getvalue().decode("utf-8-sig")
    return upload.name, parse_parts(StringIO(content, newline=""), upload.name)


def render_candidate(title: str, candidate: Candidate, parts: list[Part], stock: Stock,
                     sheet: int, key: str) -> None:
    st.subheader(title, anchor=False)
    checked = candidate.validation
    layout = candidate.layout
    if checked.errors:
        st.error("Layout failed validation.")
        for error in checked.errors:
            st.text(error)
        return
    utilization = utilization_percent(parts, stock, layout.placements, checked)
    used = st.columns(3)
    used[0].metric("Sheets used", candidate.sheets_used)
    used[1].metric("Copies placed", f"{len(layout.placements)} / {len(parts)}")
    used[2].metric("Utilization", f"{utilization:.2f}%" if utilization is not None else "—")
    st.caption(f"{candidate.name} · {candidate.elapsed_seconds * 1000:.1f} ms including validation")

    on_sheet = [p for p in layout.placements if p.sheet == sheet]
    if not on_sheet:
        st.caption(f"Sheet {sheet} is unused in this layout.")
    drawing = sheet_svg(stock, on_sheet, sheet)
    st.image(drawing, width="stretch", alt=f"{title} placements on sheet {sheet}")

    if checked.missing:
        reasons = dict(layout.unplaced)
        with st.expander(f"Unplaced copies ({len(checked.missing)})", expanded=True):
            for part in checked.missing:
                reason = explain_unplaced(part, stock, reasons.get(part, ""))
                st.text(f"{part.copy_id} · {reason}")

    stream = StringIO()
    write_placements(stream, layout.placements)
    downloads = st.columns(2)
    downloads[0].download_button("Placements CSV", stream.getvalue(), f"{key}-placements.csv",
                                 "text/csv", key=f"{key}-csv", on_click="ignore")
    downloads[1].download_button("Sheet SVG", drawing, f"{key}-sheet-{sheet}.svg",
                                 "image/svg+xml", key=f"{key}-svg", on_click="ignore",
                                 disabled=not on_sheet)

    with st.expander(f"Sheet {sheet} placement details"):
        if on_sheet:
            st.dataframe([{"Copy": p.part.copy_id, "X (mm)": p.x / 10, "Y (mm)": p.y / 10,
                           "Width (mm)": p.width / 10, "Height (mm)": p.height / 10,
                           "Rotation (°)": p.angle} for p in on_sheet], hide_index=True)
        else:
            st.caption("No placements on this sheet.")


def main() -> None:
    load_dotenv(EXAMPLES.parent / ".env", override=False)
    st.set_page_config(page_title="Metal Sheet Optimizer", layout="wide")
    st.title("Metal Sheet Optimizer")
    st.caption("Compare layouts for the same order, stock, and cutting clearances.")
    defaults = load_stock(EXAMPLES / "stock.json")

    with st.sidebar:
        st.header("Order")
        entry = st.radio("Order entry", ["CSV or sample", "Describe your order"])

    drafted = entry == "Describe your order"
    if drafted:
        approved = render_draft(defaults)
        if approved is None:
            return
        revision, parts, defaults = approved
        source = ("draft", revision)
        name = "Reviewed order"
    else:
        with st.sidebar:
            upload = st.file_uploader("Parts CSV", type=["csv"])
            try:
                name, parts = read_order(upload)
            except (ValueError, OSError) as error:
                st.error(str(error))
                return
            if upload is None:
                st.caption("Using the four-blank sample.")
        source = upload.file_id if upload is not None else None

    form_key = f"stock-draft-{source[1]}" if drafted else "stock"
    with st.sidebar:
        with st.form(form_key):
            st.subheader("Stock and spacing")
            width = st.number_input("Sheet width (mm)", min_value=0.1,
                                    value=defaults.width / 10, step=0.1, format="%.1f")
            height = st.number_input("Sheet height (mm)", min_value=0.1,
                                     value=defaults.height / 10, step=0.1, format="%.1f")
            count = st.number_input("Available sheets", min_value=0, value=defaults.available_sheets)
            margin = st.number_input("Edge margin (mm)", min_value=0.0,
                                     value=defaults.margin / 10, step=0.1, format="%.1f")
            gap = st.number_input("Part gap (mm)", min_value=0.0,
                                  value=defaults.gap / 10, step=0.1, format="%.1f")
            grade = st.text_input("Material grade", defaults.grade)
            thickness = st.text_input("Thickness (mm)", millimetres(defaults.thickness))
            submitted = st.form_submit_button("Run comparison", type="primary", width="stretch")

    with st.expander(f"Parts preview · {len(parts)} copies"):
        preview = {}
        for part in parts:
            if part.part_id not in preview:
                preview[part.part_id] = {"Part": part.part_id, "Width (mm)": part.width / 10,
                                         "Height (mm)": part.height / 10, "Quantity": 0,
                                         "Rotations": " / ".join(str(a) for a in part.angles)}
            preview[part.part_id]["Quantity"] += 1
        st.dataframe(list(preview.values()), hide_index=True)

    if submitted or (not drafted and "result" not in st.session_state):
        st.session_state.pop("result", None)
        try:
            if not grade.strip():
                raise ValueError("Enter the material grade.")
            stock = replace(defaults, grade=grade.strip(),
                            thickness=grid_length(thickness, "Thickness"),
                            width=grid_length(width, "Sheet width"),
                            height=grid_length(height, "Sheet height"), available_sheets=count,
                            margin=grid_length(margin, "Edge margin", allow_zero=True),
                            gap=grid_length(gap, "Part gap", allow_zero=True))
            if 2 * stock.margin >= min(stock.width, stock.height):
                raise ValueError("The edge margin leaves no usable area on the sheet.")
            started = perf_counter()
            comparison = compare_layouts(parts, stock)
            st.session_state.result = (source, stock, comparison, perf_counter() - started)
        except ValueError as error:
            st.error(str(error))
            return

    result = st.session_state.get("result")
    if result is None or result[0] != source:
        st.info("Run the comparison to see layouts for this order.")
        return
    _, stock, comparison, elapsed = result

    st.caption(f"{name} · {millimetres(stock.width)} × {millimetres(stock.height)} mm · "
               f"{stock.available_sheets} available · Comparison took {elapsed * 1000:.1f} ms")
    baseline = comparison.baseline
    best = comparison.best
    if baseline.validation.complete and best.validation.complete:
        saved = baseline.sheets_used - best.sheets_used
        if saved:
            st.success(f"Sheets saved: {saved}. Both layouts place all {len(parts)} copies.")
        else:
            st.info(f"Both layouts complete the order in {best.sheets_used} sheets.")
    elif best.validation.complete:
        st.success("The selected layout completes the order within the available stock.")
    if comparison.timed_out:
        st.warning("Search time limit reached. Showing the best checked layout found.")

    sheets = sorted({p.sheet for candidate in (baseline, best) for p in candidate.layout.placements})
    sheet = st.selectbox("Sheet to compare", sheets or [1], format_func=lambda n: f"Sheet {n}",
                         disabled=not sheets)
    left, right = st.columns(2)
    with left:
        render_candidate("Baseline", baseline, parts, stock, sheet, "baseline")
    with right:
        render_candidate("Optimized result", best, parts, stock, sheet, "optimized")
    render_planning_tools(parts, stock, comparison)


if __name__ == "__main__":
    main()
