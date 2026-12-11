"""S5 'Transactions' tab: the row No in column AQ from 1 Dec 2026 (README 'S5 row No').

No = Payment Date as YYYYMMDD + the row's count within that date (202612030004), given by an
ARRAYFORMULA in AQ. The bot only reads it. An inserted or deleted row renumbers the later rows of
its own date, so such a date is held instead of being transformed again.
"""
import unittest

import pandas as pd

from src.logic.s5_row_no import (
    S5_NO_MIN,
    check_s5_row_nos,
    is_s5_transactions_tab,
    s5_held_days,
    s5_held_note,
    s5_missed_nos,
)

HEADER = ["Txn ID", "Payment Date", "Market / Entity", "Category", "Bank", "Description",
          "QBO Import", "Final Amount to be take (different currency)", "No"]

# Sheet date serials: 46356 = 30 Nov 2026, 46357 = 1 Dec, 46358 = 2 Dec.
NOV30, DEC1, DEC2 = 46356, 46357, 46358


def _frame(rows, header_row=1):
    """rows: (txn, date, description, method, amount, no)."""
    data = [[t, d, "S5", "Infra", "S5 CC Card - 1981", desc, m, a, no] for t, d, desc, m, a, no in rows]
    df = pd.DataFrame(data, columns=HEADER)
    df.attrs["header_row"] = header_row
    return df


class CheckTests(unittest.TestCase):
    def test_formula_nos_pass(self):
        df = _frame([
            (6331, NOV30, "nov row", "Expenses", 1, pd.NA),   # AQ empty before 1 Dec
            (6332, DEC1, "a", "Journal", 11.15, 202612010001),
            (6333, DEC1, "b", "", 3, 202612010002),
        ])
        self.assertIsNone(check_s5_row_nos(df, transformed_nos={202612010001}))

    def test_transform_file_with_txn_id_nos_stops(self):
        # A Dec Transform file still numbered by Txn ID: every row would look new (AQ Nos are
        # far above 6394) and Dec 1-6 would post twice.
        df = _frame([(6332, DEC1, "a", "Journal", 1, 202612010001)])
        problem = check_s5_row_nos(df, transformed_nos={6332, 6394})
        self.assertIn("6332, 6394", problem)
        self.assertIn("post twice", problem)

    def test_duplicate_no_stops_and_names_both_rows(self):
        # A value pasted over the formula.
        df = _frame([
            (6332, DEC1, "a", "Journal", 1, 202612010001),
            (6333, DEC1, "copy of a", "Journal", 1, 202612010001),
        ])
        problem = check_s5_row_nos(df, transformed_nos=set())
        self.assertIn("No 202612010001 is on rows 2 and 3", problem)

    def test_a_value_that_is_not_an_aq_no_stops(self):
        for bad in (5, "abc", 202613450001, "#REF!"):
            with self.subTest(bad=bad):
                df = _frame([(6332, DEC1, "a", "Journal", 1, bad)])
                self.assertIn("row 2", check_s5_row_nos(df, transformed_nos=set()))

    def test_ready_dec_row_without_a_no_stops(self):
        # The formula was deleted or typed over: with No 0 the row would never be selected.
        df = _frame([
            (6332, DEC1, "a", "Journal", 1, 202612010001),
            (6333, DEC1, "b", "Expenses", 2, pd.NA),
            (6334, DEC1, "no method yet", pd.NA, 3, pd.NA),   # empty AK: empty AQ is right
        ])
        problem = check_s5_row_nos(df, transformed_nos=set())
        self.assertIn("rows 3 have a QBO Import but no No", problem)
        self.assertNotIn("4", problem.split("rows ")[1].split(" have")[0])

    def test_aq_before_1_dec_is_not_read(self):
        df = _frame([(6331, NOV30, "nov", "Expenses", 1, "anything")])
        self.assertIsNone(check_s5_row_nos(df, transformed_nos=set()))

    def test_sheet_rows_follow_the_header_row_and_skipped_blank_rows(self):
        df = _frame([(6332, DEC1, "a", "Journal", 1, 5)])
        df.index = [4]  # df_from_values keeps positions: 4 blank rows dropped above
        self.assertIn("row 6 ", check_s5_row_nos(df, transformed_nos=set()))

    def test_deleted_row_is_not_a_stop(self):
        # Its date is held at step 10d instead (s5_held_days), so other dates still post.
        df = _frame([(6332, DEC1, "a", "Journal", 1, 202612010001)])
        self.assertIsNone(check_s5_row_nos(df, transformed_nos={202612010001, 202612010002}))


class MissedTests(unittest.TestCase):
    def test_ready_rows_below_the_checkpoint_not_in_the_transform_file(self):
        ready = {202612010001, 202612010005, 202612060002, 6340}
        missed = s5_missed_nos(ready, last_processed=202612060001, transformed_nos={202612010001})
        # 202612060002 is above the checkpoint (new, not missed); 6340 is a Nov Txn ID.
        self.assertEqual(missed, {202612010005})

    def test_no_min_is_1_dec_2026(self):
        self.assertEqual(S5_NO_MIN, 202612010000)


class HeldTests(unittest.TestCase):
    def test_row_inserted_on_a_date_holds_that_date(self):
        # 3 Dec rows 0001-0003 were transformed (10, 20, 30). A 5.00 row is inserted before
        # 0002: raw now reads 0002=5, 0003=20, 0004=30. 0004 looks new but is the old 0003.
        transform = {202612030001: 10.0, 202612030002: 20.0, 202612030003: 30.0, 202612020001: 7.0}
        raw = {202612030001: 10.0, 202612030002: 5.0, 202612030003: 20.0, 202612030004: 30.0,
               202612020001: 7.0}
        self.assertEqual(s5_held_days(transform, raw), {20261203: 202612030002})

    def test_row_deleted_on_a_date_holds_that_date(self):
        transform = {202612030001: 10.0, 202612030002: 20.0}
        raw = {202612030001: 20.0}
        self.assertEqual(s5_held_days(transform, raw), {20261203: 202612030001})

    def test_unchanged_dates_are_not_held(self):
        transform = {202612030001: 10.0, 202612030002: 20.0}
        raw = {202612030001: 10.04, 202612030002: 20.0, 202612030003: 99.0}  # 0.05 tolerance
        self.assertEqual(s5_held_days(transform, raw), {})

    def test_txn_id_nos_are_ignored(self):
        self.assertEqual(s5_held_days({6394: 400000.0}, {}), {})

    def test_note_names_the_date_the_no_and_the_waiting_rows(self):
        note = s5_held_note({20261206: 202612060001}, {20261206: {202612060002}})
        self.assertIn("held 06 Dec 2026", note)
        self.assertIn("202612060002", note)
        self.assertIn("No 202612060001 no longer shows its Transform amount", note)


class LayoutTests(unittest.TestCase):
    def test_transactions_tab_is_recognised_by_its_headers(self):
        self.assertTrue(is_s5_transactions_tab(_frame([])))
        old = pd.DataFrame(columns=["CO", "Date", "Category", "No"])
        self.assertFalse(is_s5_transactions_tab(old))


if __name__ == "__main__":
    unittest.main()
