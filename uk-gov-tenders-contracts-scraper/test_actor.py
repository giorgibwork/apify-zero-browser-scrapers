import asyncio
import datetime
import json
import pathlib
import sys
import time
import unittest

BASE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from src.main import (  # noqa: E402
    clean_text,
    default_published_from,
    matches_filters,
    parse_release,
    resolve_published_from,
    scrape_tenders,
)

CF_RELEASE = {
    "ocid": "ocds-b5fd17-abc123",
    "id": "1e88c012-cb34-4bad-8f1c-bb3b49c4d10b-924137",
    "date": "2026-12-09T15:40:02Z",
    "tag": ["tender"],
    "tender": {
        "id": "C4N124968917",
        "title": "Survey Data Processing Software",
        "description": "Seeking a survey data processing solution for infrastructure projects.",
        "datePublished": "2026-12-09T15:40:02Z",
        "status": "active",
        "classification": {"scheme": "CPV", "id": "71355000", "description": "Surveying services"},
        "additionalClassifications": [
            {"scheme": "CPV", "id": "71355000"},
            {"scheme": "CPV", "id": "79311000", "description": "Survey services"},
        ],
        "value": {"amount": 25000, "currency": "GBP"},
        "tenderPeriod": {"endDate": "2026-12-23T17:00:00Z"},
        "documents": [
            {"id": "1", "documentType": "tenderNotice", "url": "https://www.contractsfinder.service.gov.uk/Notice/1e88c012-cb34-4bad-8f1c-bb3b49c4d10b"}
        ],
    },
    "parties": [
        {
            "id": "GB-CFS-320894",
            "name": "Ferrovial BAM Rail Systems",
            "address": {"streetAddress": "1 Evershott St", "locality": "London", "postalCode": "NW1 2ND", "countryName": "UK"},
            "contactPoint": {"name": "David Roberts", "email": "david.roberts@example.com", "telephone": "07345734383"},
            "roles": ["buyer"],
        }
    ],
    "buyer": {"id": "GB-CFS-320894", "name": "Ferrovial BAM Rail Systems"},
}

FTS_RELEASE = {
    "ocid": "ocds-h6vhtk-07ceaf",
    "id": "116733-2026",
    "tag": ["award", "contract"],
    "date": "2026-12-09T15:42:31Z",
    "parties": [
        {
            "name": "ENVIRONMENT AGENCY",
            "id": "GB-PPON-PNWW-1475-NYLN",
            "address": {"locality": "London", "postalCode": "SW1P 4DF", "countryName": "United Kingdom", "region": "UKI32"},
            "contactPoint": {"email": "procurement@defra.gov.uk"},
            "roles": ["buyer"],
        },
        {
            "name": "AtkinsRealis UK Limited",
            "id": "GB-PPON-PLLV-1772-YDYN",
            "address": {"locality": "Epsom, Surrey", "postalCode": "KT18 5BW", "region": "UKJ26"},
            "contactPoint": {"email": "benjamin.smith@atkinsrealis.example"},
            "roles": ["supplier"],
        },
    ],
    "buyer": {"id": "GB-PPON-PNWW-1475-NYLN", "name": "ENVIRONMENT AGENCY"},
    "tender": {
        "id": "C36611",
        "title": "Climate Change Risk Assessment for Defra",
        "description": "Assess climate risks to the Environment Agency fleet.",
        "status": "complete",
        "procurementMethod": "selective",
    },
    "awards": [{"id": "1", "status": "active", "value": {"amount": 64254.6, "currency": "GBP"}}],
    "contracts": [{"id": "1", "status": "active", "value": {"amountGross": 77105.52, "amount": 64254.6, "currency": "GBP"}}],
}

EXPECTED_FIELDS = [
    "ocid", "noticeId", "source", "title", "status", "stage", "buyerName", "valueGbp",
    "currency", "publishedDate", "deadlineDate", "region", "postcode", "cpvCodes",
    "contactName", "contactEmail", "contactPhone", "descriptionSnippet", "noticeUrl", "scrapedAt",
]


class TestParsing(unittest.TestCase):
    def test_contracts_finder_release(self):
        item = parse_release(CF_RELEASE, "contracts_finder", scraped_at="2026-12-09T16:00:00Z")
        self.assertIsNotNone(item)
        self.assertEqual(list(item.keys()), EXPECTED_FIELDS)
        self.assertEqual(item["ocid"], "ocds-b5fd17-abc123")
        self.assertEqual(item["noticeId"], "C4N124968917")
        self.assertEqual(item["source"], "contracts_finder")
        self.assertEqual(item["title"], "Survey Data Processing Software")
        self.assertEqual(item["status"], "active")
        self.assertEqual(item["stage"], "tender")
        self.assertEqual(item["buyerName"], "Ferrovial BAM Rail Systems")
        self.assertEqual(item["valueGbp"], 25000)
        self.assertEqual(item["currency"], "GBP")
        self.assertEqual(item["publishedDate"], "2026-12-09T15:40:02Z")
        self.assertEqual(item["deadlineDate"], "2026-12-23T17:00:00Z")
        self.assertEqual(item["region"], "London")
        self.assertEqual(item["postcode"], "NW1 2ND")
        self.assertEqual(item["cpvCodes"], ["71355000", "79311000"])
        self.assertEqual(item["contactName"], "David Roberts")
        self.assertEqual(item["contactEmail"], "david.roberts@example.com")
        self.assertEqual(item["contactPhone"], "07345734383")
        self.assertIn("survey data processing", item["descriptionSnippet"].lower())
        self.assertEqual(item["noticeUrl"], "https://www.contractsfinder.service.gov.uk/Notice/1e88c012-cb34-4bad-8f1c-bb3b49c4d10b")
        self.assertEqual(item["scrapedAt"], "2026-12-09T16:00:00Z")

    def test_find_a_tender_release_value_from_award(self):
        item = parse_release(FTS_RELEASE, "find_a_tender", scraped_at="2026-12-09T16:00:00Z")
        self.assertIsNotNone(item)
        self.assertEqual(item["source"], "find_a_tender")
        self.assertEqual(item["buyerName"], "ENVIRONMENT AGENCY")
        self.assertEqual(item["valueGbp"], 64254.6)
        self.assertEqual(item["status"], "complete")
        self.assertEqual(item["stage"], "award,contract")
        self.assertEqual(item["region"], "UKI32")
        self.assertEqual(item["postcode"], "SW1P 4DF")
        self.assertEqual(item["contactEmail"], "procurement@defra.gov.uk")
        self.assertEqual(item["contactPhone"], "")
        self.assertEqual(item["noticeUrl"], "https://www.find-tender.service.gov.uk/Notice/116733-2026")

    def test_contract_value_fallback(self):
        rel = json.loads(json.dumps(FTS_RELEASE))
        rel["awards"] = []
        item = parse_release(rel, "find_a_tender")
        self.assertEqual(item["valueGbp"], 64254.6)

    def test_filters_and_date_default(self):
        item = parse_release(CF_RELEASE, "contracts_finder")
        self.assertTrue(matches_filters(item, keyword="SURVEY"))
        self.assertTrue(matches_filters(item, keyword="ferrovial"))
        self.assertFalse(matches_filters(item, keyword="cyber-security"))
        self.assertTrue(matches_filters(item, min_value_gbp=20000))
        self.assertFalse(matches_filters(item, min_value_gbp=30000))
        self.assertFalse(matches_filters({**item, "valueGbp": None}, min_value_gbp=1))
        expected = (datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=14)).isoformat()
        self.assertEqual(default_published_from(), expected)
        self.assertEqual(resolve_published_from(""), expected)
        self.assertEqual(resolve_published_from("not-a-date"), expected)
        self.assertEqual(resolve_published_from("2026-01-02T99:00:00Z"), "2026-01-02")
        self.assertEqual(clean_text("  a\n \t b  "), "a b")
        self.assertIsNone(parse_release({}, "contracts_finder"))
        self.assertIsNone(parse_release({"tender": {}}, "contracts_finder"))


class TestSchemas(unittest.TestCase):
    def test_actor_schemas(self):
        actor = json.loads((BASE / ".actor" / "actor.json").read_text(encoding="utf-8"))
        inp = json.loads((BASE / ".actor" / "input_schema.json").read_text(encoding="utf-8"))
        out = json.loads((BASE / ".actor" / "output_schema.json").read_text(encoding="utf-8"))
        dataset = json.loads((BASE / ".actor" / "dataset_schema.json").read_text(encoding="utf-8"))

        self.assertLess(len(actor["description"]), 240)
        self.assertEqual(actor["output"], "./output_schema.json")
        self.assertEqual(actor["input"], "./input_schema.json")

        props = inp["properties"]
        self.assertEqual(props["source"]["enum"], ["both", "contracts_finder", "find_a_tender"])
        self.assertEqual(props["source"]["prefill"], "contracts_finder")
        self.assertEqual(props["source"]["default"], "contracts_finder")
        self.assertEqual(props["keyword"]["prefill"], "")
        self.assertEqual(props["keyword"]["default"], "")
        self.assertEqual(props["publishedFrom"]["prefill"], "")
        self.assertEqual(props["publishedFrom"]["default"], "")
        self.assertEqual(props["minValueGbp"]["prefill"], 0)
        self.assertEqual(props["minValueGbp"]["default"], 0)
        self.assertEqual(props["maxItems"]["prefill"], 10)
        self.assertEqual(props["maxItems"]["default"], 10)
        self.assertEqual(props["maxItems"]["minimum"], 1)
        self.assertEqual(props["maxItems"]["maximum"], 1000)

        self.assertIn("overview", dataset["views"])
        self.assertEqual(dataset["views"]["overview"]["transformation"]["fields"], EXPECTED_FIELDS)
        self.assertIn("overview", out["properties"]["tenders"]["template"])

        reqs = (BASE / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("apify", reqs)
        self.assertIn("httpx[http2]", reqs)
        dockerfile = (BASE / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("apify/actor-python", dockerfile)
        for rel in ("src/__init__.py", "src/__main__.py", "src/main.py", "README.md"):
            self.assertTrue((BASE / rel).exists(), rel)


class TestLiveSmoke(unittest.TestCase):
    def test_live_both_sources_real_tenders_with_contacts(self):
        start = time.monotonic()
        try:
            items = asyncio.run(scrape_tenders(source="both", max_items=30))
        except Exception as exc:  # network unreachable in sandbox -> explicit skip, not a fake pass
            self.skipTest(f"live UK OCDS APIs unreachable: {type(exc).__name__}: {exc}")
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 10, f"live scrape too slow: {elapsed:.1f}s")
        self.assertGreaterEqual(len(items), 5, f"expected >=5 tenders, got {len(items)}")
        with_email = [i for i in items if i.get("contactEmail")]
        with_phone = [i for i in items if i.get("contactPhone")]
        self.assertGreaterEqual(len(with_email), 5, f"expected >=5 buyer emails, got {len(with_email)}/{len(items)}")
        self.assertGreaterEqual(len(with_phone), 1, f"expected >=1 buyer phone, got {len(with_phone)}/{len(items)}")
        for item in items:
            self.assertEqual(list(item.keys()), EXPECTED_FIELDS)
            self.assertTrue(item["title"])
            self.assertTrue(item["buyerName"])
            self.assertIn(item["source"], ("contracts_finder", "find_a_tender"))
            self.assertTrue(item["noticeUrl"].startswith("http"))
        print(f"\n[live] {len(items)} tenders in {elapsed:.1f}s | emails={len(with_email)} phones={len(with_phone)} "
              f"| e.g. {with_email[0]['buyerName']} <{with_email[0]['contactEmail']}> £{with_email[0]['valueGbp']}")


if __name__ == "__main__":
    unittest.main()
