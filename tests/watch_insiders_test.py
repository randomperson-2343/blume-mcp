"""Synthetic ownership reports and anonymous House index fixtures, no HTTP."""
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit" / "scripts"))
import watch_insiders as w


def index(*forms, **values):
    n = len(forms)
    recent = {
        "form": forms, "primaryDocument": ["xslF345X05/ownership.xml"]*n,
        "accessionNumber": [f"0000000008-25-{i:06}" for i in range(n)],
        "filingDate": ["2025-03-15"]*n, **values,
    }
    return json.dumps({"cik":"0000000009", "filings":{"recent":recent}}).encode()


def tx(code, side="A", price="12.50", derivative=False):
    field = "derivativeTransaction" if derivative else "nonDerivativeTransaction"
    return f"""<{field}>
        <securityTitle><value>Stock</value></securityTitle>
        <transactionDate><value>2025-03-12</value></transactionDate>
        <transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>
        <transactionAmounts>
            <transactionShares><value>50.125</value></transactionShares>
            <transactionPricePerShare><value>{price}</value></transactionPricePerShare>
            <transactionAcquiredDisposedCode><value>{side}</value></transactionAcquiredDisposedCode>
        </transactionAmounts></{field}>"""


def ownership(form="4", rows="", deriv="", issuer=9, owner=8):
    return f"""<ownershipDocument xmlns="urn:example">
        <documentType>{form}</documentType>
        <issuer><issuerName>Example company</issuerName>
            <issuerCik>{issuer}</issuerCik><issuerTradingSymbol>DEMO</issuerTradingSymbol></issuer>
        <reportingOwner><reportingOwnerId>
            <rptOwnerName>Example owner</rptOwnerName><rptOwnerCik>{owner}</rptOwnerCik>
        </reportingOwnerId><reportingOwnerAddress>private value</reportingOwnerAddress></reportingOwner>
        <nonDerivativeTable>{rows}</nonDerivativeTable>
        <derivativeTable>{deriv}</derivativeTable>
        <footnotes><footnote>private value</footnote></footnotes></ownershipDocument>""".encode()


def house_row(number, surname="Example", district="XX01", filing="P", stamp="4/2/2025"):
    return f"""<Member><Last>{surname}</Last><First>Test</First><FilingType>{filing}</FilingType>
        <StateDst>{district}</StateDst><Year>2025</Year><FilingDate>{stamp}</FilingDate>
        <DocID>{number}</DocID></Member>"""


def house_index(rows, name="2025FD.xml"):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, f"<FinancialDisclosure>{rows}</FinancialDisclosure>")
    return out.getvalue()


class InsiderTests(unittest.TestCase):
    def test_cik_roles_codes_prices_and_fixed_urls(self):
        xml = ownership(rows=tx("P")+tx("S","D","")+tx("A",price="0")+tx("F","D"),
                        deriv=tx("M",derivative=True))
        get = Mock(side_effect=[index("8-K","4"), xml])
        row, = w.fetch("insiders","0009",get)
        self.assertEqual([a.args[0] for a in get.call_args_list], [
            "https://data.sec.gov/submissions/CIK0000000009.json",
            "https://www.sec.gov/Archives/edgar/data/9/000000000825000001/ownership.xml"])
        self.assertEqual(row["date"],"2025-03-15")
        self.assertIn("0000000008-25-000001-index.html", row["url"])
        self.assertFalse(row["partial"])
        self.assertEqual(row["grade"],"official")
        for s in ("Issuer: Example company", "Reporting owner(s): Example owner",
                  "2025-03-12", "Purchase", "Sale", "50.125 disposed", "unit price 12.50",
                  "price unspecified", "award", "price 0", "tax payment", "Derivative",
                  "5 transaction rows", "does not imply misconduct"):
            self.assertIn(s, row["summary"])
        self.assertNotIn("private value", json.dumps(row))

    def test_reporting_owner_as_query(self):
        get = Mock(side_effect=[index("4/A"),ownership("4/A", tx("G"),issuer=8,owner=9)])
        row, = w.fetch("insiders","9",get)
        self.assertIn("amendment", row["title"])
        self.assertIn("Gift", row["summary"])
        self.assertNotIn("Purchase",row["summary"])

    def test_initial_and_annual(self):
        holding = """<nonDerivativeHolding><securityTitle><value>Stock</value></securityTitle>
            <postTransactionAmounts><sharesOwnedFollowingTransaction><value>1010</value>
            </sharesOwnedFollowingTransaction></postTransactionAmounts></nonDerivativeHolding>"""
        get = Mock(side_effect=[index("3","5/A"),ownership("3",holding),ownership("5/A",tx("J"))])
        initial, annual = w.fetch("insiders","9",get)
        self.assertIn("Initial holdings", initial["title"])
        self.assertIn("holding 1010", initial["summary"])
        self.assertIn("0 transaction rows", initial["summary"])
        self.assertIn("Annual ownership",annual["title"])
        self.assertIn("Amendment",annual["summary"])
        self.assertIn("Other",annual["summary"])

    def test_volume_limit_and_index_only(self):
        get = Mock(side_effect=[index(*(["4"]*123)), ownership(rows=tx("S")*32), OSError("private value")])
        rows = w.fetch("insiders","9",get)
        self.assertEqual(get.call_count, 3)
        self.assertEqual(len(rows),100)
        self.assertEqual(len({r["id"] for r in rows}),100)
        self.assertTrue(all(len(r["summary"]) <= 1800 for r in rows))
        self.assertIn("of 32 rows",rows[0]["summary"])
        self.assertTrue(all(r["partial"] for r in rows[1:]))
        self.assertNotIn("private value", json.dumps(rows))

    def test_index_only_when_details_do_not_match(self):
        for body in (ownership(issuer=8),ownership("3"),b"<html/>",b"<bad",
                     b'<!DOCTYPE x [<!ENTITY y "test">]>'+ownership()):
            row, = w.fetch("insiders","9",Mock(side_effect=[index("4"),body]))
            self.assertTrue(row["partial"])
            self.assertIn("index only",row["summary"])

    def test_no_untrusted_path(self):
        for target in ("../../file.xml","https://example.invalid/x.xml","xslF345X05/%2e%2e.xml",
                       "xslF345X05//x.xml","file.pdf","file.xml?x","file.xml#fragment"):
            get = Mock(return_value=index("4", primaryDocument=[target]))
            row, = w.fetch("insiders","9",get)
            self.assertTrue(row["partial"])
            get.assert_called_once()

    def test_reject_malformed_index(self):
        for data in (b"{}", index("3",filingDate=[]),index("4", accessionNumber=["../bad"]),
                     index("5",filingDate=["2025-02-29"]),index("4").replace(b'0000000009',b'1')):
            with self.assertRaises(ValueError):
                w.fetch("insiders","9",Mock(return_value=data))
        self.assertEqual(w.fetch("insiders","9",Mock(return_value=index("10-Q"))),[])

    def test_invalid_input_never_calls_get(self):
        get = Mock()
        for q in ("0","-1","12345678901","https://example.invalid","house 2010",
                  "house 9999","٠١٢","house 2025 a/../b","123\n","house 2025 abc?"):
            with self.assertRaises(ValueError):
                w.fetch("insiders", q, get)
        with self.assertRaises(ValueError):
            w.fetch("other","9",get)
        get.assert_not_called()

    def test_clerk_index_filters_and_links(self):
        get = Mock(return_value=house_index(house_row(11111111)+house_row(2222222,"Other","YY02",stamp="10/2/2025")
                                            +house_row(3333333,filing="A")))
        for q in ("house 2025 XX", "house 2025 XX01", "house 2025 example"):
            row, = w.fetch("insiders", q, get)
            self.assertEqual(row["date"],"2025-04-02")
            self.assertEqual(row["url"],"https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2025/11111111.pdf")
            self.assertIn("Filing date only",row["summary"])
            self.assertTrue(row["partial"])
        rows = w.fetch("insiders","house 2025",get)
        self.assertEqual([r["date"] for r in rows],["2025-10-02","2025-04-02"])
        self.assertEqual(get.call_count,4)
        self.assertTrue(all(call.args==("https://disclosures-clerk.house.gov/public_disc/financial-pdfs/2025FD.zip",)
                            for call in get.call_args_list))

    def test_bad_house_file(self):
        for raw in (b"html", house_index(house_row("../")),
                    house_index(house_row("123"),name="../2025FD.xml"),house_index("")):
            with self.assertRaises(ValueError):
                w.fetch("insiders","house 2025",Mock(return_value=raw))


if __name__ == "__main__":
    unittest.main()
