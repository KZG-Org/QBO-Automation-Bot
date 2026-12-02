"""KZO TH: from 23 Nov 2026, Expense and Journal rows post from 'Transfer from' / 'Transfer to'.

Agreed with the TH team on 2026-12-02:
- Expense: Credit Transfer from, Debit Transfer to.
- Journal, any sign: Debit Transfer from, Credit Transfer to. Withdrawal example: Debit
  Withdrawal / Credit Payment Gateway - TH. Deposit example (No 1129072): Debit Payment
  Gateway - TH / Credit Deposit.

Rows dated before 23 Nov 2026, other countries, other clients, and rows where either column is
blank keep the old accounts: W ('If Journal/Expense method: Another records') and Sub Category.
"""
import unittest

import pandas as pd

from src.logic.transformer import transform_raw

ACCOUNTS = {
    "Bank:Payment Gateway - TH": "1",
    "Revenue:Deposit": "2",
    "Expense:Withdrawal": "3",
    "Bank:99G Card 3 - 7474": "4",
    "Expense:Softwares": "5",
    "Expense:Domain": "6",
    "Bank:KZO FIN OPS TRC 1": "7",
}
MAPPINGS = {"accounts": ACCOUNTS, "locations": {"TH": "1", "PH": "2"}, "accounts_meta": {}}


def _journal_row(**overrides):
    # Old logic would post Softwares (Sub Category) against 99G Card 3 - 7474 (W), so every
    # assertion below tells the old and new accounts apart.
    row = {
        "No": 1129001,
        "Date": "2026-11-29",
        "Category": "Operating",
        "Type": "Softwares",
        "Item Description": "test",
        "CO": "TH",
        "QBO Method": "Journal",
        "Reclass": "",
        "USD - QBO": 100.0,
        "If Journal/Expense Method": "99G Card 3 - 7474",
        "QBO Transfer Fr": "Payment Gateway - TH",
        "QBO Transfer To": "Deposit",
    }
    row.update(overrides)
    return row


def _expense_row(**overrides):
    row = {
        "No": 1129002,
        "Date": "2026-11-29",
        "Category": "Operating",
        "Type": "Domain",
        "Item Description": "test",
        "CO": "TH",
        "QBO Method": "Expense",
        "Reclass": "",
        "USD - QBO": -100.0,
        "If Journal/Expense Method": "99G Card 3 - 7474",
        "QBO Transfer Fr": "KZO FIN OPS TRC 1",
        "QBO Transfer To": "Softwares",
    }
    row.update(overrides)
    return row


def _run(rows, country="TH", client_name="KZO"):
    return transform_raw(pd.DataFrame(rows), country, 0, 0, 0, MAPPINGS, {}, client_name)


def _debit_credit(result):
    j = result.journals
    debit = j[j["Amount"] > 0]
    credit = j[j["Amount"] < 0]
    assert len(debit) == 1 and len(credit) == 1, j[["Account", "Amount"]]
    return debit.iloc[0]["Account"], credit.iloc[0]["Account"]


class KzoThJournalTests(unittest.TestCase):
    def test_deposit_debits_transfer_from_and_credits_transfer_to(self):
        result = _run([_journal_row(**{"USD - QBO": 100.0})])

        self.assertEqual(_debit_credit(result), ("Payment Gateway - TH", "Deposit"))
        self.assertTrue((result.journals["Remarks"] == "Ready to sync").all())

    def test_withdrawal_debits_transfer_from_and_credits_transfer_to(self):
        row = _journal_row(**{
            "USD - QBO": -100.0,
            "QBO Transfer Fr": "Withdrawal",
            "QBO Transfer To": "Payment Gateway - TH",
        })
        result = _run([row])

        self.assertEqual(_debit_credit(result), ("Withdrawal", "Payment Gateway - TH"))

    def test_amounts_are_the_absolute_value_on_both_lines(self):
        for usd in (100.0, -100.0):
            with self.subTest(usd=usd):
                j = _run([_journal_row(**{"USD - QBO": usd})]).journals
                self.assertEqual(sorted(j["Amount"].tolist()), [-100.0, 100.0])

    def test_reclass_flag_does_not_change_the_sides(self):
        result = _run([_journal_row(Reclass="Reclass")])

        self.assertEqual(_debit_credit(result), ("Payment Gateway - TH", "Deposit"))

    def test_starts_on_23_nov_2026(self):
        result = _run([_journal_row(Date="2026-11-23")])

        self.assertEqual(_debit_credit(result), ("Payment Gateway - TH", "Deposit"))

    def test_rows_before_23_nov_keep_sub_category_and_w(self):
        result = _run([_journal_row(Date="2026-11-22")])

        self.assertEqual(_debit_credit(result), ("99G Card 3 - 7474", "Softwares"))

    def test_other_country_keeps_sub_category_and_w(self):
        result = _run([_journal_row(CO="PH")], country="PH")

        self.assertEqual(_debit_credit(result), ("99G Card 3 - 7474", "Softwares"))

    def test_other_kzo_client_keeps_sub_category_and_w(self):
        result = _run([_journal_row()], client_name="KZO Sports")

        self.assertEqual(_debit_credit(result), ("99G Card 3 - 7474", "Softwares"))

    def test_blank_transfer_to_keeps_sub_category_and_w(self):
        result = _run([_journal_row(**{"QBO Transfer To": ""})])

        self.assertEqual(_debit_credit(result), ("99G Card 3 - 7474", "Softwares"))

    def test_blank_transfer_from_keeps_sub_category_and_w(self):
        result = _run([_journal_row(**{"QBO Transfer Fr": None})])

        self.assertEqual(_debit_credit(result), ("99G Card 3 - 7474", "Softwares"))


class KzoThExpenseTests(unittest.TestCase):
    def _expense(self, result):
        self.assertEqual(len(result.expenses), 1)
        return result.expenses.iloc[0]

    def test_credits_transfer_from_and_debits_transfer_to(self):
        exp = self._expense(_run([_expense_row()]))

        self.assertEqual(exp["Account (Cr)"], "KZO FIN OPS TRC 1")
        self.assertEqual(exp["Expense Account (Dr)"], "Softwares")
        self.assertAlmostEqual(exp["Expense Line Amount"], 100.0)
        self.assertEqual(exp["Remarks"], "Ready to sync")

    def test_rows_before_23_nov_keep_sub_category(self):
        exp = self._expense(_run([_expense_row(Date="2026-11-22")]))

        self.assertEqual(exp["Expense Account (Dr)"], "Domain")

    def test_other_country_keeps_sub_category(self):
        exp = self._expense(_run([_expense_row(CO="PH")], country="PH"))

        self.assertEqual(exp["Expense Account (Dr)"], "Domain")

    def test_blank_transfer_to_keeps_old_accounts(self):
        exp = self._expense(_run([_expense_row(**{"QBO Transfer To": ""})]))

        # Old logic: Transfer from when filled (else W) is credited, Sub Category is debited.
        self.assertEqual(exp["Account (Cr)"], "KZO FIN OPS TRC 1")
        self.assertEqual(exp["Expense Account (Dr)"], "Domain")

    def test_blank_transfer_from_keeps_old_accounts(self):
        exp = self._expense(_run([_expense_row(**{"QBO Transfer Fr": ""})]))

        self.assertEqual(exp["Account (Cr)"], "99G Card 3 - 7474")
        self.assertEqual(exp["Expense Account (Dr)"], "Domain")


if __name__ == "__main__":
    unittest.main()
