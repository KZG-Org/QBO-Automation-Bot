"""S5 'Transactions' tab: the row No in column AQ from 1 Dec 2026 (README 'S5 row No').

The Txn ID (column A) is kept equal to the sheet row number minus 1, so a row inserted in the
middle renumbers every row below it, and the Transform file's Nos no longer match raw (Nov 2026).
From 1 Dec 2026 the row id is column AQ ('No'), filled by an ARRAYFORMULA in the sheet:

    No = Payment Date as YYYYMMDD, then the row's count within that date: 202612030004

An inserted or deleted row now only renumbers the later rows of its own date. The bot reads AQ
and never writes it (a value typed into the formula's range would break the formula).

Transform stops (Transform = ERROR, the reason in 'Transform Note') when:
  * the Transform file holds a No below 202612010000 (a Txn ID): every row would look new,
  * two rows hold the same No (a pasted value over the formula),
  * an AQ value is not a YYYYMMDD#### No dated from 1 Dec 2026,
  * a row dated from 1 Dec 2026 has a QBO Import but no No (the formula is missing or broken):
    with No 0 it would never be selected, without a word.
A date with a transformed No that no longer shows its Transform amount in raw, or is gone from
raw, is held: a row was inserted or deleted on that date (the Nos after it moved), or changed
after it was transformed. Nothing of that date is transformed and 'Pending Nos Note' names it
(s5_held_days / s5_held_note); other dates go ahead.
"""
from __future__ import annotations

import pandas as pd

from src.logic.raw_adapter import S5_NO_START, _clean_headers, _find_col, _s5_serial_or_text_dates

S5_NO_MIN = int(S5_NO_START.strftime("%Y%m%d")) * 10000  # 202612010000
_COUNT_MAX = 9999
_FIX = "then set Transform to READY again"


def is_s5_transactions_tab(raw_df: pd.DataFrame) -> bool:
    """The 2026-S5 Tech P&L 'Transactions' layout (headers 'Txn ID' and 'Payment Date')."""
    if raw_df is None:
        return False
    cleaned = _clean_headers(raw_df.iloc[:0])
    return _find_col(cleaned, ["Txn ID"]) is not None and _find_col(cleaned, ["Payment Date"]) is not None


def is_s5_no(value: int) -> bool:
    """True for a YYYYMMDD#### No dated 1 Dec 2026 or later."""
    if value < S5_NO_MIN or value > 99991231 * 10000 + _COUNT_MAX:
        return False
    day = pd.to_datetime(str(value // 10000), format="%Y%m%d", errors="coerce")
    return pd.notna(day) and day >= S5_NO_START


def s5_no_day(value: int) -> int:
    """The YYYYMMDD part of an S5 No."""
    return int(value) // 10000


def _cell_no(value) -> int | None | str:
    """AQ cell -> int No, None when blank, or the text as shown when it is not a whole number."""
    if value is None or value is pd.NA or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if text == "":
        return None
    num = pd.to_numeric(text.replace(",", ""), errors="coerce")
    if pd.isna(num) or float(num) != int(num):
        return text
    return int(num)


def _listed(values: list, limit: int = 10) -> str:
    shown = ", ".join(str(v) for v in values[:limit])
    return shown + (f" and {len(values) - limit} more" if len(values) > limit else "")


def check_s5_row_nos(raw_df: pd.DataFrame, transformed_nos: set[int]) -> str | None:
    """The reason Transform must stop, or None. Reads only.

    raw_df is the tab as read_s5_raw_df returns it (raw headers, attrs['header_row']). Its index
    is the row's position below the header, so sheet row = index + header_row + 1.
    """
    cleaned = _clean_headers(raw_df.iloc[:0])
    names = dict(zip(cleaned.columns, raw_df.columns))
    no_name, date_name = _find_col(cleaned, ["No"]), _find_col(cleaned, ["Payment Date"])
    if no_name is None or date_name is None:
        return "⛔ S5 'Transactions' tab: no 'No' (AQ) or 'Payment Date' header. Put it back, " + _FIX + "."
    no_col, date_col = raw_df[names[no_name]], raw_df[names[date_name]]
    method_name = _find_col(cleaned, ["QBO Import"])
    methods = (raw_df[names[method_name]] if method_name is not None
               else pd.Series(pd.NA, index=raw_df.index))

    header_row = int(raw_df.attrs.get("header_row") or 1)
    dates = _s5_serial_or_text_dates(date_col)
    rows_by_no: dict[int, list[int]] = {}
    bad: list[str] = []
    unnumbered: list[int] = []
    for index, cell, day, method in zip(raw_df.index, no_col.tolist(), dates.tolist(), methods.tolist()):
        sheet_row = int(index) + header_row + 1
        no = _cell_no(cell)
        is_dec = pd.notna(day) and day >= S5_NO_START
        if no is None and is_dec and _cell_no(method) is not None:
            unnumbered.append(sheet_row)
        if no is None or (not is_dec and not (isinstance(no, int) and is_s5_no(no))):
            continue  # AQ is not read before 1 Dec
        if not isinstance(no, int) or not is_s5_no(no):
            bad.append(f"row {sheet_row} shows '{cell}'")
            continue
        rows_by_no.setdefault(no, []).append(sheet_row)

    problems = []
    old = sorted(n for n in transformed_nos if 0 < n < S5_NO_MIN)
    if old:
        problems.append(
            f"the Transform file holds Nos from before the AQ No ({_listed(old)}). Every row would "
            f"look new and post twice. Change its No column to the rows' AQ Nos first"
        )
    if bad:
        problems.append(
            f"No (column AQ) must be YYYYMMDD + 4 digits from 20261201: {_listed(bad)}. Check the "
            f"Payment Date, and that the AQ formula was not typed over"
        )
    if unnumbered:
        problems.append(
            f"rows {_listed(unnumbered)} have a QBO Import but no No in column AQ, so they would never "
            f"be posted. Check the formula in AQ6333 (README 'S5 row No')"
        )
    dups = sorted((no, rows) for no, rows in rows_by_no.items() if len(rows) > 1)
    if dups:
        problems.append(
            _listed([f"No {no} is on rows {' and '.join(map(str, rows))}" for no, rows in dups])
            + ". A pasted value sits over the AQ formula: clear those cells so the formula fills them"
        )
    if problems:
        return "⛔ S5 'Transactions' tab: " + ". ".join(problems) + ", " + _FIX + "."
    return None


def s5_missed_nos(ready_nos: set[int], last_processed: int, transformed_nos: set[int]) -> set[int]:
    """Ready rows with an AQ No the checkpoint already passed that the Transform file never got.

    The checkpoint is the highest No transformed, i.e. the latest date reached. A row of an
    earlier date that is added, or gets its QBO Import, after that sits below it for good.
    s5_held_days keeps back the dates whose Nos moved.
    """
    return {n for n in ready_nos if S5_NO_MIN <= n <= last_processed and n not in transformed_nos}


def s5_held_days(transform_amounts: dict[int, float], raw_amounts: dict[int, float]) -> dict[int, int]:
    """{date (YYYYMMDD): first transformed No that no longer shows its Transform amount in raw}.

    A row inserted on a date gives the rows after it new Nos, so a transformed No then points at
    another row (usually another amount), and a No that is new or missing on that date may be a
    row that is already in the Transform file. The reconciler's rule: largest absolute amount per
    No, 0.05 tolerance. The caller leaves ERROR-retry Nos out of transform_amounts.
    """
    held: dict[int, int] = {}
    for t_no in sorted(n for n in transform_amounts if n >= S5_NO_MIN):
        raw_amt = raw_amounts.get(t_no)
        if raw_amt is None or abs(raw_amt - transform_amounts[t_no]) > 0.05:
            held.setdefault(s5_no_day(t_no), t_no)
    return held


def s5_held_note(held: dict[int, int], kept_back: dict[int, set[int]]) -> str:
    """'Pending Nos Note' text for the dates s5_held_days holds."""
    parts = []
    for day, bad_no in sorted(held.items()):
        label = pd.to_datetime(str(day), format="%Y%m%d").strftime("%d %b %Y")
        rows = kept_back.get(day) or set()
        waiting = f" ({len(rows)} row(s) waiting: {_listed(sorted(rows), 5)})" if rows else ""
        parts.append(
            f"held {label}{waiting}: No {bad_no} no longer shows its Transform amount in raw. "
            f"If a row was inserted or deleted on that date, move the new row below that date's "
            f"last row (or put the deleted row back) so the Nos return. If a posted row was "
            f"changed, make QBO and the Transform row match it. Then run Transform again"
        )
    return "; ".join(parts)
