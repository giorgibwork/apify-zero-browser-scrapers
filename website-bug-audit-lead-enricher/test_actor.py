"""Unit + live smoke tests for website-bug-audit-lead-enricher.

Unit tests are pure/offline (fixture HTML). The live test audits the 3
prefilled defaults and asserts SUCCEEDED-equivalent behaviour: 3 items,
well-formed fields, finished in <8s (Apify's automated health-check budget).
"""

import asyncio
import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.main import (  # noqa: E402
    DEFAULT_URLS,
    analyze_html,
    audit_urls,
    clean_email,
    domain_of,
    extract_contacts,
    is_junk_email,
    normalize_url,
    parse_copyright_year,
    parse_php_version,
    php_is_eol,
    sales_hook,
    whatsapp_digits,
)

CURRENT_YEAR = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).year

BUGGY_HTML = f"""<!doctype html><html><head><title>Acme Plumbing Leeds</title>
<meta name="generator" content="WordPress 6.4"></head>
<body><p>Powered by PHP/7.4.33</p>
<a href="https://wa.me/07123456789">WhatsApp us</a>
<a href="https://www.instagram.com/acmeplumbing/">Insta</a>
<a href="https://www.linkedin.com/company/acme-plumbing-ltd">LinkedIn</a>
<p>Email hello@acme-plumbing.co.uk or call 0113 496 0000</p>
<footer>&copy; 2019 Acme Ltd</footer></body></html>"""

CLEAN_HTML = f"""<!doctype html><html><head><title>Good Site</title>
<meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body><form action="/book"><input type="text"></form>
<a href="tel:+441134960000">Call</a>
<a href="https://wa.me/441134960000">WhatsApp</a>
<a href="mailto:hi@good-site.example.org">Email</a>
<footer>Copyright {CURRENT_YEAR} Good Ltd</footer></body></html>"""


class TestHelpers(unittest.TestCase):
    def test_normalize_url_adds_https(self):
        self.assertEqual(normalize_url("example.com"), "https://example.com")
        self.assertEqual(normalize_url(" https://x.co/a "), "https://x.co/a")
        self.assertEqual(normalize_url("http://x.co"), "http://x.co")

    def test_domain_of(self):
        self.assertEqual(domain_of("https://www.Python.org/docs"), "www.python.org")

    def test_junk_email_filter(self):
        for junk in [
            "logo@2x.png",
            "someone@wixpress.com",
            "bot@sentry.io",
            "admin@wordpress.com",
            "me@example.com",
            "photo@site.jpg",
            "x@site.webp",
        ]:
            self.assertTrue(is_junk_email(junk), junk)
            self.assertEqual(clean_email(junk), "")
        self.assertEqual(clean_email("Hello@Acme.co.uk"), "hello@acme.co.uk")

    def test_php_and_copyright_parsers(self):
        self.assertEqual(parse_php_version("PHP/7.4.33", ""), "7.4.33")
        self.assertTrue(php_is_eol("7.4.33"))
        self.assertFalse(php_is_eol("8.2.1"))
        self.assertEqual(parse_copyright_year("&copy; 2018-2021 Acme"), 2021)
        self.assertIsNone(parse_copyright_year("no notice here"))


class TestExtraction(unittest.TestCase):
    def test_contacts_from_buggy_fixture(self):
        c = extract_contacts(BUGGY_HTML)
        self.assertEqual(c["email"], "hello@acme-plumbing.co.uk")
        self.assertEqual(c["phone"], "0113 496 0000")
        self.assertEqual(c["whatsapp"], "https://wa.me/07123456789")
        self.assertEqual(c["instagram"], "https://www.instagram.com/acmeplumbing/")
        self.assertIn("linkedin.com/company/acme-plumbing-ltd", c["linkedin"])

    def test_whatsapp_07_digits_detected(self):
        self.assertTrue(whatsapp_digits("https://wa.me/07123456789").startswith("0"))
        self.assertFalse(whatsapp_digits("https://wa.me/441134960000").startswith("0"))

    def test_obfuscated_email(self):
        c = extract_contacts("<p>hello [at] acme-plumbing.co [dot] uk</p>")
        self.assertEqual(c["email"], "hello@acme-plumbing.co.uk")


class TestAnalyze(unittest.TestCase):
    def test_buggy_fixture_flags(self):
        a = analyze_html(
            BUGGY_HTML, "", headers={"x-powered-by": "PHP/7.4.33"},
            ssl_status="BROKEN", ttfb_ms=2600,
        )
        issues = a["issuesSummary"].split("|")
        for expected in [
            "SSL_BROKEN", "NO_MOBILE_VIEWPORT", "EOL_PHP", "BROKEN_WHATSAPP_07",
            "NO_TAP_TO_CALL", "NO_HOME_BOOKING_OR_FORM", "SLOW_LOAD", "STALE_COPYRIGHT",
        ]:
            self.assertIn(expected, issues)
        self.assertEqual(a["bugsCount"], len(issues))
        self.assertEqual(a["phpVersion"], "7.4.33")
        self.assertEqual(a["copyrightYear"], 2019)
        self.assertEqual(a["pageTitle"], "Acme Plumbing Leeds")
        self.assertGreaterEqual(a["bugScore"], 80)
        self.assertLessEqual(a["bugScore"], 100)

    def test_clean_fixture_no_bugs(self):
        a = analyze_html(CLEAN_HTML, "", ssl_status="OK", ttfb_ms=120)
        self.assertEqual(a["issues"], [])
        self.assertEqual(a["bugScore"], 0)
        self.assertEqual(a["contacts"]["email"], "hi@good-site.example.org")
        self.assertEqual(a["contacts"]["phone"], "+441134960000")

    def test_zoom_locked_and_http_only(self):
        doc = (
            '<html><head><meta name="viewport" '
            'content="width=device-width, maximum-scale=1, user-scalable=no">'
            "<title>X</title></head><body><form></form>"
            '<a href="tel:+12345678901">c</a></body></html>'
        )
        a = analyze_html(doc, "", ssl_status="HTTP_ONLY", ttfb_ms=100)
        self.assertIn("MOBILE_ZOOM_LOCKED", a["issues"])
        self.assertIn("HTTP_ONLY", a["issues"])
        self.assertNotIn("NO_MOBILE_VIEWPORT", a["issues"])

    def test_sales_hook_references_top_issue(self):
        hook = sales_hook("acme.co.uk", ["SSL_BROKEN", "NO_TAP_TO_CALL"], 200)
        self.assertIn("acme.co.uk", hook)
        self.assertIn("SSL", hook)
        self.assertNotIn("\n", hook)
        clean = sales_hook("acme.co.uk", [], 200)
        self.assertIn("clean", clean)


class TestSchemas(unittest.TestCase):
    def test_actor_json_description_under_240(self):
        root = os.path.dirname(os.path.abspath(__file__))

        def load(rel):
            with open(os.path.join(root, rel)) as fh:
                return json.load(fh)

        actor = load(".actor/actor.json")
        self.assertLess(len(actor["description"]), 240)
        self.assertEqual(actor["output"], "./output_schema.json")

        inp = load(".actor/input_schema.json")
        props = inp["properties"]
        three = ["https://example.com", "https://www.python.org", "https://www.iana.org"]
        self.assertEqual(props["urls"]["prefill"], three)
        self.assertEqual(props["urls"]["default"], three)
        self.assertTrue(props["checkContactPage"]["prefill"])
        self.assertEqual(props["maxConcurrency"]["prefill"], 8)
        self.assertEqual((props["maxConcurrency"]["minimum"], props["maxConcurrency"]["maximum"]), (1, 25))
        self.assertEqual(props["timeoutSeconds"]["prefill"], 10)
        self.assertEqual((props["timeoutSeconds"]["minimum"], props["timeoutSeconds"]["maximum"]), (3, 30))

        ds = load(".actor/dataset_schema.json")
        fields = ds["views"]["overview"]["transformation"]["fields"]
        for f in [
            "inputUrl", "finalUrl", "domain", "httpStatus", "sslStatus", "ttfbMs",
            "pageTitle", "bugScore", "bugsCount", "issuesSummary", "phpVersion",
            "copyrightYear", "email", "phone", "instagram", "whatsapp", "linkedin",
            "salesHook", "auditedAt",
        ]:
            self.assertIn(f, fields)


class TestLiveSmoke(unittest.TestCase):
    def test_defaults_three_items_under_8s(self):
        start = time.perf_counter()
        items = asyncio.run(asyncio.wait_for(audit_urls(DEFAULT_URLS), timeout=30))
        elapsed = time.perf_counter() - start
        print(f"\n[live] {len(items)} items in {elapsed:.2f}s")
        self.assertEqual(len(items), 3)
        self.assertLess(elapsed, 8.0)
        for item in items:
            for field in [
                "inputUrl", "finalUrl", "domain", "httpStatus", "sslStatus", "ttfbMs",
                "pageTitle", "bugScore", "bugsCount", "issuesSummary", "phpVersion",
                "copyrightYear", "email", "phone", "instagram", "whatsapp",
                "linkedin", "salesHook", "auditedAt",
            ]:
                self.assertIn(field, item)
            self.assertIn(item["sslStatus"], {"OK", "BROKEN", "HTTP_ONLY"})
            self.assertTrue(0 <= item["bugScore"] <= 100)
            self.assertEqual(item["bugsCount"], len(item["issuesSummary"].split("|")) if item["issuesSummary"] else 0)
            self.assertGreater(item["httpStatus"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
