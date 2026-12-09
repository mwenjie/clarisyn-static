"""Check all local user-facing links and anchors without a browser."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote
import unittest

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / f for f in ("index.html", "about/index.html", "contact/index.html", "services/index.html", "author/admin/index.html", "industries/index.html")]
SERVICE_IDS = {"data-engineering", "data-migration", "data-analytics-bi", "data-strategy", "data-governance-security", "tailored-it-solutions"}

class Document(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.ids, self.links, self.cards, self.forms = [], [], [], []
        self.feed(path.read_text())
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a: self.ids.append(a["id"])
        if tag == "a" and "href" in a:
            self.links.append(a["href"])
            if "clarisyn-service-card-link" in a.get("class","").split():
                self.cards.append(a["href"])
        if tag == "form": self.forms.append(a)

class StaticTests(unittest.TestCase):
    def test_links_and_anchors(self):
        docs = {p.resolve(): Document(p) for p in PAGES}
        for p,d in docs.items():
            for href in d.links:
                with self.subTest(page=p.name, href=href):
                    self.assertNotIn(href, ("", "#"))
                    u = urlsplit(href)
                    if u.scheme or u.netloc: continue
                    t = (p.parent / unquote(u.path)).resolve() if u.path else p
                    if t.is_dir(): t = t / "index.html"
                    self.assertTrue(t.is_file(), str(t))
                    if u.fragment:
                        self.assertIn(t,docs)
                        self.assertEqual(docs[t].ids.count(unquote(u.fragment)),1)

    def test_every_service_has_a_clickable_card_and_destination(self):
        home,service=Document(PAGES[0]),Document(PAGES[3])
        self.assertEqual({urlsplit(x).fragment for x in home.cards},SERVICE_IDS)
        self.assertEqual(len(home.cards),6)
        self.assertTrue(SERVICE_IDS.issubset(service.ids))
        self.assertIn("service-approach",service.ids)

    def test_industry_navigation_and_business_context(self):
        industry = Document(ROOT / "industries/index.html")
        self.assertTrue({f"industry-{i}" for i in range(1, 6)}.issubset(industry.ids))
        for page in PAGES:
            doc = Document(page)
            self.assertTrue(any("industries/index.html" in link for link in doc.links) or page == ROOT / "industries/index.html")
        services = PAGES[3].read_text()
        self.assertEqual(services.count("<h3>Business challenge</h3>"), 6)
        self.assertEqual(services.count("<h3>Business accelerators</h3>"), 6)
        self.assertEqual(services.count("<h3>Technical accelerators</h3>"), 6)

    def test_contact_form_is_not_a_wordpress_ajax_form(self):
        contact=Document(PAGES[2])
        self.assertEqual(contact.forms[0]["action"], "../api/contact")
        self.assertIn("clarisyn-contact-form",contact.ids)
        self.assertIn("contact-form-status",contact.ids)
        self.assertNotIn("kb_process_ajax_submit",PAGES[2].read_text())

if __name__ == "__main__":
    unittest.main()
