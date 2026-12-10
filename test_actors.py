import json, pathlib, sys, unittest

BASE = pathlib.Path.home() / "projects" / "apify-actors"
sys.path.insert(0, str(BASE / "goodfirms-b2b-agency-scraper"))
from src.main import clean_website, parse_goodfirms_html, with_page as gf_page
sys.path.pop(0)
sys.modules.pop("src", None)
sys.modules.pop("src.main", None)

sys.path.insert(0, str(BASE / "kwork-ru-projects-scraper"))
from src.main import clean_text, parse_kwork_html, with_page as kw_page


class TestApifyActors(unittest.TestCase):
    def test_actor_schemas_valid(self):
        for slug in ("goodfirms-b2b-agency-scraper", "kwork-ru-projects-scraper"):
            ad = BASE / slug / ".actor"
            aj = json.loads((ad / "actor.json").read_text(encoding="utf-8"))
            ij = json.loads((ad / "input_schema.json").read_text(encoding="utf-8"))
            dj = json.loads((ad / "dataset_schema.json").read_text(encoding="utf-8"))
            self.assertLessEqual(len(aj["description"]), 300)
            self.assertEqual(ij["properties"]["maxItems"]["default"], 5)
            self.assertIn("overview", dj["views"])

    def test_goodfirms_helpers_and_parser(self):
        self.assertEqual(clean_website("https://bilberrry.com/?utm_source=goodfirms&ref=1"), "https://bilberrry.com?ref=1")
        self.assertIn("page=2", gf_page("https://www.goodfirms.co/companies/web-development-agency", 2))
        sample = '<li class="firm-wrapper" entity-name="TestAgency"><a href="https://test.co?utm_source=gf" class="visit-website">TestAgency</a><span class="rating-number">4.9</span><a href="/company/testagency#rev" class="visit-profile">12 Reviews</a><div class="firm-pricing"><span>$50/hr</span></div><div class="firm-location"><span>London, UK</span></div></li>'
        rows = parse_goodfirms_html(sample, "https://www.goodfirms.co/companies/web-development-agency")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["agencyName"], "TestAgency")
        self.assertEqual(rows[0]["website"], "https://test.co")
        self.assertEqual(rows[0]["rating"], 4.9)
        self.assertEqual(rows[0]["reviewCount"], 12)
        self.assertEqual(rows[0]["location"], "London, UK")

    def test_kwork_utf8_parser(self):
        self.assertEqual(clean_text("&laquo;Парсер&raquo; <b>OK</b>"), "«Парсер» OK")
        self.assertIn("page=2", kw_page("https://kwork.ru/projects?c=41", 2))
        payload = {"wantsListData": {"pagination": {"last_page": 3, "data": [{"id": 123, "name": "Парсер &laquo;Тест&raquo;", "description": "Нужен скрипт", "priceLimit": "5000.00", "possiblePriceLimit": 12000, "kwork_count": 4, "views_dirty": "99", "category_id": "41", "user": {"username": "buyer1"}, "orderManagerStatusDone": 7, "files": [1, 2]}]}}}
        html_doc = f"<script>window.stateData = {json.dumps(payload, ensure_ascii=False)};window.other=1;</script>"
        rows, last_p = parse_kwork_html(html_doc, "https://kwork.ru/projects?c=41")
        self.assertEqual(last_p, 3)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Парсер «Тест»")
        self.assertEqual(rows[0]["budgetRub"], 5000)
        self.assertEqual(rows[0]["maxBudgetRub"], 12000)
        self.assertEqual(rows[0]["projectUrl"], "https://kwork.ru/projects/123")
