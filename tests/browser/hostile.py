"""Hostile text in every place where text from outside reaches a page. It must show as plain text, or not at all.

GitHub does not run these on every pull request. Run them before each release, in every browser, and
after a change to how a page shows or saves text from outside: python -m tests.browser chromium hostile

Each test runs once as the site is, and once with its security policy switched off. The policy would stop most scripts
that got into a page, so only the second run shows whether they got there.
"""

import json
from urllib.parse import quote

from tests.browser.base import HOSTILE, PageTest, in_ms, pilot

# What must never be in a page: attributes that run something, links that do, and elements that only HOSTILE has.
INJECTED = """[...document.querySelectorAll("*")].filter((node) =>
    [...node.attributes].some(({ name, value }) => /^on/.test(name) || (/^(href|src|data|action)$/.test(name) && /^\\s*javascript:/i.test(value)))
    || node.matches('img[src="x"], iframe, title ~ title') || (node.tagName === "SCRIPT" && /window.ran/.test(node.text)))
  .map((node) => node.outerHTML.slice(0, 200))"""


class HostileTest(PageTest):
    """The tests, with the policy as it is."""

    def check(self, where: str, page=None):
        """Fail if hostile text became a part of the page, or ran."""
        page = page or self.page
        page.wait_for_timeout(50)  # an onerror runs a moment after its picture was added
        self.assertEqual(page.evaluate(INJECTED), [], where)
        self.assertIsNone(page.evaluate("window.ran ?? null"), where)

    def test_links(self):
        """The part of an address after the #, which anyone can write in a link."""
        for text in HOSTILE:
            for start in ("ZDV.html#", "ZDV.html#DEN/iap/", "map.html#", "map.html#DEN/", "index.html#"):
                for path in (start + text, start + quote(text, safe="")):
                    with self.subTest(path=path):
                        self.open(path)
                        self.check(path)

    def test_typed(self):
        """The search, the box that finds a chart, the search of the map, and that of the aircraft tool."""
        self.site = "large"
        self.open("ZDV.html#DEN")
        for text in HOSTILE:
            for box in ("#search", "#find"):
                self.page.fill(box, text)
                self.page.press(box, "Enter")
                self.check(f"{text} in {box}")
        self.see("#heading", "DEN - DENVER INTL")
        self.page.click("#tools-button")
        self.page.click("#tools-menu > :nth-child(1)")
        self.page.wait_for_selector("#tool-body input")
        for text in HOSTILE:
            self.page.locator("#tool-body input").first.fill(text)
            self.check(f"{text} in the aircraft tool")
        self.site = "full"
        self.open("map.html")
        for text in HOSTILE:
            self.page.fill("#search", text)
            self.page.press("#search", "Enter")
            self.check(f"{text} on the map")

    def test_saved(self):
        """Everything the site reads back from the browser's storage. The charts must still show."""
        for text in HOSTILE:
            chart = {"center": "ZDV", "airport": "DEN", "type": "iap", "name": text}
            entries = [chart, {**chart, "airport": text}, {**chart, "center": text}, {**chart, "type": text},
                       {**chart, "expires": in_ms(hours=5), "opened": text}, text, {text: text}]
            values = {
                "pins": entries, "recent": entries, "pages": {f"DEN/iap/{text}": text, text: 3},
                "turned": {text: 90, "09077IL7.PDF": text},
                "echo.ZDV": [text, "9V5"], "echo-pins.ZDV": [{"airport": text, "expires": None}],
                "menu-centers": [text, "ZDV"], "default-approaches": [text], "approaches.DEN": [text],
                "runways-off.DEN": {"off": [text], "expires": in_ms(hours=5)},
                "session.ZDV": {"positions": ["ZDV", text, f"{text}_TWR"], "expires": in_ms(hours=5)},
                "inbound-airports.ZDV": {"asked": in_ms(), "checked": in_ms(), "airports": {
                    "DEN": {"count": 1, "departing": 1, "filed": {"star": {text: 1, "AALLE4": text}, "dp": text}},
                    "COS": {"count": text, "filed": text}, text: {"count": 1}}},
                "opened-airports.ZDV": [{"airport": text, "left": in_ms()}, {"airport": "DEN", "left": text}, text],
            }
            plain = ("codes.ZDV", "map-layer", "dark-charts", "center", "flyer", "expired-closed", "colors", "clock", "weather")
            for what, saved in (("in the right shape", {name: json.dumps(value) for name, value in values.items()}),
                                ("by itself", {name: text for name in values}), ("as JSON", {name: json.dumps(text) for name in values})):
                with self.subTest(text=text, what=what):
                    self.save({f"artcc.{name}": value for name, value in {**saved, **dict.fromkeys(plain, text), "inbound": "both"}.items()})
                    self.open("ZDV.html#DEN")
                    self.assertEqual(len(self.texts("#charts h2")), 6)
                    self.check("the page of ZDV")
                    self.page.click("#session-button")
                    self.check("the session window")
                    for path in ("index.html", "preferences.html", "map.html"):
                        self.open(path)
                        self.check(path)
                    self.page.evaluate("localStorage.clear()")

    def test_backup(self):
        """A pasted backup with one hostile value in it is refused, and nothing of it is saved."""
        self.open("preferences.html")
        for text in HOSTILE:
            pin = {"center": "ZDV", "airport": "DEN", "type": "iap", "name": "ILS", "expires": None}
            for name, value in (("colors", text), ("codes.ZDV", text), (text, "on"), ("turned", {text: 90}), (f"echo.{text}", ["9V5"]),
                                ("pins", [pin, {**pin, "airport": text}]), ("session.ZDV", {"positions": [text], "expires": in_ms(hours=5)})):
                with self.subTest(name=name, text=text):
                    backup = {"artcc-charts-backup": 1, "made": "2026-12-23T06:00:00.000Z", "saved": {name: value}}
                    self.page.fill("#backup-text", json.dumps(backup))
                    self.page.click("#backup-restore")
                    self.assertFalse(self.page.is_visible("#restore-confirm"))
                    self.assertEqual(self.page.evaluate("Object.keys(localStorage)"), [])
                    self.check("the preferences")

    def test_vatsim(self):
        """The weather and the flight plans that VATSIM sends, which pilots write themselves."""
        session = json.dumps({"positions": ["ZDV"], "expires": in_ms(hours=6)})
        for text in HOSTILE:
            plan = {"departure": "KCLE", "arrival": "KDEN", "route": f"{text} AALLE4 {text}", "remarks": text}
            pilots = [pilot(flight_plan=plan, callsign=text), pilot(flight_plan={**plan, "arrival": text, "departure": text}),
                      pilot(groundspeed=text), pilot(latitude=text), pilot(flight_plan=text), text, None]
            self.answers.update({"metar.vatsim.net": f"KDEN 230853Z 34005KT 10SM CLR 05/M03 A3012 RMK {text}",
                                 "data.vatsim.net": json.dumps({"pilots": pilots})})
            with self.subTest(text=text):
                self.save({"artcc.session.ZDV": session, "artcc.inbound": "both"})
                self.open("ZDV.html#DEN")
                self.page.wait_for_selector("#wind:not([hidden])")
                self.page.wait_for_selector(".tab-inbound")
                self.see("#charts .filed-count", "↓1")
                self.check("the page of ZDV")
            for host in ("metar.vatsim.net", "data.vatsim.net"):
                self.answers[host] = text
            self.open("ZDV.html#DEN")
            self.assertEqual(len(self.texts("#charts h2")), 6)
            self.check("an answer that is only hostile text")

    def test_photo_credit(self):
        """The credit of an aircraft photo, which anyone can edit. It is HTML, and only its text is used."""
        for text in HOSTILE:
            with self.subTest(text=text):
                info = {"thumburl": "https://upload.wikimedia.org/x.png", "descriptionurl": "https://commons.wikimedia.org/wiki/x",
                        "extmetadata": {"Artist": {"value": f"Someone {text}"}, "LicenseShortName": {"value": f"CC {text}"},
                                        "LicenseUrl": {"value": text}}}
                self.answers["commons.wikimedia.org"] = json.dumps({"query": {"pages": [{"imageinfo": [info]}]}})
                self.open("ZDV.html")
                self.page.click("#tools-button")
                self.page.click("#tools-menu > :nth-child(1)")
                self.page.locator("#tool-body input").first.fill("b738")
                self.page.keyboard.press("Enter")
                self.page.wait_for_selector(".aircraft-photo:not([hidden])")
                self.assertIn("Someone", self.texts(".aircraft-photo")[0])
                self.check("the aircraft tool")

    def test_faa_names(self):
        """The names of airports, cities, charts, navaids and approach controls in the FAA's files."""
        self.site = "hostile"
        self.open("ZDV.html#DEN")
        self.see("#heading", f"DEN - {HOSTILE[0]}")
        names = self.texts("#charts a.open")
        for text in HOSTILE:
            self.assertTrue(any(text in name for name in names), text)
        self.check("the charts of DEN")
        for number in range(1, len(HOSTILE)):  # opens charts, so that their names are in the viewer and the row of recent ones
            self.page.locator("#charts .t-iap a.open").nth(number).click()
            self.page.locator("#charts .t-iap .set-pin").nth(number).click()
        self.check("the viewer")
        self.page.click("#session-button")
        self.check("the session window")
        self.open("ZDV.html")
        for typed in ("x0", "x1", "window"):
            self.page.fill("#search", typed)
            self.page.wait_for_selector("#results a")
            self.check("the search")
        for number in range(len(HOSTILE)):
            for path in (f"ZDV.html#X{number:02}", f"map.html#X{number:02}", f"map.html#H{number:02}"):
                self.open(path)
                self.check(path)
        self.page.fill("#search", "window")
        self.check("the search of the map")


class WithoutPolicyTest(HostileTest):
    """The same tests with the policy switched off."""

    policy = False


class PolicyTest(PageTest):
    """The security policy itself."""

    def test_stops_scripts_and_other_websites(self):
        """If hostile text did get into a page, its script would not run, and it could not send anything to another website."""
        for path in ("index.html", "ZDV.html#DEN", "map.html", "preferences.html", "about.html"):
            with self.subTest(path=path):
                self.open(path)
                self.page.evaluate("""() => {
                    window.stopped = []; // the browser's own report of what the policy stopped
                    document.addEventListener("securitypolicyviolation", (event) => stopped.push(event.effectiveDirective));
                    document.body.insertAdjacentHTML("beforeend", "<img src=x onerror='window.ran=1'><svg onload='window.ran=1'></svg>");
                    const script = document.createElement("script");
                    script.text = "window.ran = 1";
                    document.body.append(script);
                }""")
                self.page.wait_for_timeout(200)
                self.assertIsNone(self.page.evaluate("window.ran ?? null"))
                self.assertFalse(self.page.evaluate("fetch('https://example.com/', { mode: 'no-cors' }).then(() => true, () => false)"))
                self.wait_until(lambda: any("connect" in part for part in self.page.evaluate("stopped")), "the report of the browser")
                self.assertGreaterEqual(sum("script" in part for part in self.page.evaluate("stopped")), 2)
                self.errors.clear()  # some browsers also say it in the console
