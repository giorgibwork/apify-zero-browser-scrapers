import asyncio
import json
import pathlib
import re
import sys
import time
import unittest

BASE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from src.main import (  # noqa: E402
    _AwaitableList,
    _parse_officers_regex,
    _parse_overview_regex,
    _parse_search_regex,
    parse_company_overview_html,
    parse_officers_html,
    parse_search_html,
    scrape_companies,
    search_url,
)

SEARCH_HTML = """
<li class="type-company"> <h3> <a href="{{url}}"title="View company" class="govuk-link"> {{{title}}}</a> </h3> <p class="meta crumbtrail"> {{{description}}} </p> </li>
<li class="type-company"> <h3> <a class="govuk-link" href="/company/14958636" title="View company"> ACE DENTAL CLINIC LTD </a> </h3> <p class="meta crumbtrail"> 14958636 - Incorporated on 24 June 2023 </p> <p>1 Woodstock Road, Manchester, M16 0HR</p> </li>
<li class="type-company"> <h3> <a class="govuk-link" href="/company/NI606626" title="View company"> ABBEY DENTAL CLINIC LTD </a> </h3> <p class="meta crumbtrail"> NI606626 - Incorporated on 15 March 2011 </p> <p>Unit 1a Loughshore Court, BT37 0SN</p> </li>
"""

OVERVIEW_HTML = """
<h1>ACE DENTAL CLINIC LTD</h1>
<dl><dt>Registered office address</dt><dd><span id="roa-address">1 Woodstock Road, Manchester, M16 0HR</span></dd></dl>
<dl><dt>Company status</dt><dd id="company-status">Active</dd></dl>
<dl><dt>Company type</dt><dd><span id="company-type-value">Private limited Company</span></dd></dl>
<dl><dt>Incorporated on</dt><dd id="company-creation-date">24 June 2023</dd></dl>
<h2 id="sic-title">Nature of business (SIC)</h2>
<ul><li><span id="sic0">86230 - Dental practice activities</span></li><li><span id="sic1">86900 - Other human health activities</span></li></ul>
"""

OFFICERS_HTML = """
<h2 id="company-appointments"><span class="govuk-visually-hidden">Officers:</span> 2 officers / 1 resignations</h2>
<div class="appointments-list">
 <div class="appointment-1"><span id="officer-name-1"><a href="/officers/abc/appointments">AKRAM, Hamza</a></span>
  <dl><dt>Role <span id="officer-status-tag-1">Active</span></dt><dd id="officer-role-1">Director</dd></dl></div>
 <div class="appointment-2"><span id="officer-name-2"><a href="/officers/def/appointments">OLD, Rita</a></span>
  <dl><dt>Role <span id="officer-status-tag-2">Resigned</span></dt><dd id="officer-role-2">Director</dd></dl></div>
</div>
"""


class TestParsers(unittest.TestCase):
    def test_search_skips_mustache_template(self):
        rows = parse_search_html(SEARCH_HTML)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["companyNumber"], "14958636")
        self.assertEqual(rows[0]["companyName"], "ACE DENTAL CLINIC LTD")
        self.assertEqual(rows[0]["incorporatedOn"], "24 June 2023")
        self.assertEqual(rows[0]["registeredAddress"], "1 Woodstock Road, Manchester, M16 0HR")
        self.assertEqual(rows[1]["companyNumber"], "NI606626")
        self.assertTrue(rows[0]["profileUrl"].endswith("/company/14958636"))
        for r in rows:
            self.assertNotIn("{{", r["companyName"])
            self.assertRegex(r["companyNumber"], r"^[A-Z0-9]{6,8}$")

    def test_search_regex_fallback(self):
        rows = _parse_search_regex(SEARCH_HTML)
        self.assertEqual([r["companyNumber"] for r in rows], ["14958636", "NI606626"])

    def test_overview_parser(self):
        item = parse_company_overview_html(OVERVIEW_HTML, fallback={"companyNumber": "14958636"})
        self.assertEqual(item["companyName"], "ACE DENTAL CLINIC LTD")
        self.assertEqual(item["companyStatus"], "Active")
        self.assertEqual(item["companyType"], "Private limited Company")
        self.assertEqual(item["incorporatedOn"], "24 June 2023")
        self.assertIn("M16 0HR", item["registeredAddress"])
        self.assertIn("86230", item["sicCodes"])
        self.assertIn("86900", item["sicCodes"])

    def test_overview_regex_fallback(self):
        item = _parse_overview_regex(OVERVIEW_HTML, fallback={"companyNumber": "14958636"})
        self.assertEqual(item["companyStatus"], "Active")
        self.assertIn("86230", item["sicCodes"])

    def test_officers_parser_active_only(self):
        directors, count = parse_officers_html(OFFICERS_HTML)
        self.assertEqual(count, 2)
        self.assertEqual(directors, "AKRAM, Hamza")

    def test_officers_regex_fallback(self):
        officers = _parse_officers_regex(OFFICERS_HTML)
        self.assertEqual(len(officers), 2)
        self.assertTrue(officers[0]["isActive"])
        self.assertFalse(officers[1]["isActive"])

    def test_search_url(self):
        url = search_url("dental clinic", 2)
        self.assertIn("q=dental+clinic", url)
        self.assertIn("page=2", url)
        self.assertTrue(url.endswith("/search/companies?q=dental+clinic&page=2"))

    def test_awaitable_list(self):
        result = asyncio.run(self._await_it())
        self.assertEqual(list(result), [1, 2])

    async def _await_it(self):
        return await _AwaitableList([1, 2])


class TestSchemas(unittest.TestCase):
    def test_actor_and_schemas(self):
        actor = json.loads((BASE / ".actor" / "actor.json").read_text())
        self.assertLess(len(actor["description"]), 240)
        self.assertEqual(actor["output"], "./output_schema.json")
        inp = json.loads((BASE / ".actor" / "input_schema.json").read_text())
        props = inp["properties"]
        self.assertEqual(props["queries"]["prefill"], ["dental clinic"])
        self.assertEqual(props["queries"]["default"], ["dental clinic"])
        self.assertEqual(props["maxItems"]["prefill"], 5)
        self.assertEqual(props["maxItems"]["default"], 5)
        self.assertEqual(props["maxItems"]["minimum"], 1)
        self.assertEqual(props["maxItems"]["maximum"], 500)
        self.assertIs(props["includeOfficers"]["prefill"], True)
        self.assertIs(props["includeOfficers"]["default"], True)
        self.assertIs(props["activeOnly"]["prefill"], False)
        self.assertIs(props["activeOnly"]["default"], False)
        dataset = json.loads((BASE / ".actor" / "dataset_schema.json").read_text())
        fields = dataset["views"]["overview"]["transformation"]["fields"]
        for f in ("companyName", "companyNumber", "companyStatus", "companyType",
                  "incorporatedOn", "registeredAddress", "sicCodes",
                  "activeDirectors", "officerCount", "profileUrl", "scrapedAt"):
            self.assertIn(f, fields)
        output = json.loads((BASE / ".actor" / "output_schema.json").read_text())
        self.assertIn("companies", output["properties"])


class TestLive(unittest.TestCase):
    def test_live_dental_clinic(self):
        start = time.time()
        items = scrape_companies(["dental clinic"], max_items=3, include_officers=True, active_only=False)
        elapsed = time.time() - start
        self.assertLess(elapsed, 20, f"live scrape too slow: {elapsed:.1f}s")
        self.assertGreaterEqual(len(items), 3)
        for item in items[:3]:
            self.assertRegex(item["companyNumber"], r"^[A-Z0-9]{6,8}$")
            self.assertTrue(item["companyName"])
            self.assertTrue(item["profileUrl"].endswith(item["companyNumber"]))
            self.assertIn("scrapedAt", item)
        with_directors = [i for i in items if i["activeDirectors"]]
        self.assertGreaterEqual(len(with_directors), 2, f"no directors in {items}")
        print(f"\nLIVE {len(items)} companies in {elapsed:.1f}s: "
              + "; ".join(f'{i["companyNumber"]}={i["activeDirectors"]}' for i in items))


if __name__ == "__main__":
    unittest.main()
