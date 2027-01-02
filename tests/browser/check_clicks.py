"""What visitors do on the pages, step by step."""

import json

from tests.browser.base import PageTest, in_ms, pilot

SESSION = json.dumps({"positions": ["ZDV"], "expires": in_ms(hours=6)})


class ChartTest(PageTest):
    """The page of a center: airports, charts, pins and search."""

    def test_open_a_chart_from_the_first_page(self):
        """The first page leads to ZDV, an airport lists its charts, and a chart opens from the FAA and gets an address."""
        self.open("index.html")
        self.page.click("#flyer-close")
        self.page.click('a[href^="ZDV.html"]')
        self.page.click('[data-airport="DEN"]')
        self.see("#heading", "DEN - DENVER INTL")
        self.see("#charts h2", "Approaches", "Arrivals", "Departures", "Diagram", "Other", "Minimums")
        self.page.click("#charts .t-iap a.open")
        self.assertRegex(self.page.locator("#viewer object").get_attribute("data"),
                         r"^https://aeronav\.faa\.gov/d-tpp/2612/09077IL7\.PDF#navpanes=0&view=Fit&zoom=Fit$")
        self.assertRegex(self.page.url, r"ZDV\.html#DEN/iap/ils-or-loc-rwy-07$")
        self.page.reload()
        self.see("#viewer .title span", "DEN ILS OR LOC RWY 07")
        self.see("#recent button:first-child", "DEN ILS OR LOC RWY 07")

    def test_chart_types_and_find_box(self):
        """The buttons above the charts show one type, and the box finds a chart by a part of its name."""
        self.site = "large"  # the box is only there at an airport with more than a few charts
        self.open("ZDV.html#DEN")
        self.page.click("#filters button:nth-child(2)")
        self.see("#charts h2", "Approaches")
        self.page.press("body", "/")
        self.page.keyboard.type("aalle")
        self.see("#charts h2", "Arrivals")
        self.page.click("#find-clear")
        self.see("#charts h2", "Approaches")

    def test_pins(self):
        """A pin stays for 12 hours, after a second click until it is removed, and after a third it is gone."""
        self.open("ZDV.html#DEN")
        pin = self.page.locator("#charts .t-iap .set-pin")
        pin.click()
        self.page.reload()
        self.see("#pins button:first-child", "DEN ILS OR LOC RWY 07 12h")
        [saved] = json.loads(self.saved("pins"))
        self.assertAlmostEqual(saved["expires"], in_ms(hours=12), delta=60_000)
        self.page.clock.fast_forward("13:00:00")
        self.page.reload()
        self.see("#pins button:first-child")
        pin.click()
        pin.click()
        self.assertIsNone(json.loads(self.saved("pins"))[0]["expires"])
        pin.click()
        self.assertEqual(json.loads(self.saved("pins")), [])

    def test_search(self):
        """The search finds airports by code, name and city, also in other centers, and procedures by their code."""
        self.open("ZDV.html")
        for typed, found in (("cos", "COS"), ("cleveland", "CLE"), ("kden", "DEN"), ("aalle4", "AALLE4")):
            self.page.fill("#search", typed)
            self.page.wait_for_selector("#results a")
            self.assertIn(found, self.texts("#results a")[0])
        self.page.fill("#search", "cle")
        self.wait_until(lambda: any("CLE" in text for text in self.texts("#results a")), "Cleveland")
        self.page.press("#search", "Enter")
        self.page.wait_for_url("**/ZOB.html#CLE")
        self.see("#heading", "CLE - CLEVELAND-HOPKINS INTL")
        self.page.fill("#search", "nothing like this")
        self.wait_until(lambda: any("matches" in text for text in self.texts("#results")), "the note that nothing was found")

    def test_pins_of_earlier_versions(self):
        """Pins saved before there were times and pages still show, and so do those of an earlier revision of a chart."""
        chart = {"center": "ZDV", "airport": "DEN", "type": "iap", "name": "ILS OR LOC RWY 07"}
        pins = [chart, {**chart, "type": "dp", "name": "PLAINS ONE"}, {"center": "gone"}, None, 7]
        self.save({"artcc.pins": json.dumps(pins), "artcc.recent": json.dumps([{**chart, "type": "min", "name": "TAKEOFF MINIMUMS"}])})
        self.open("ZDV.html#DEN")
        self.see("#pins button:first-child", "DEN ILS OR LOC RWY 07", "DEN PLAINS TWO")
        self.see("#recent button:first-child", "DEN TAKEOFF MINIMUMS")

    def test_storage_switched_off(self):
        """With the browser's storage blocked, the charts still show."""
        self.context.add_init_script("""for (const name of ["localStorage", "sessionStorage"])
            Object.defineProperty(window, name, { get() { throw new DOMException("blocked", "SecurityError"); } });""")
        self.open("ZDV.html#DEN")
        self.assertEqual(len(self.texts("#charts h2")), 6)

    def test_expired_charts(self):
        """The red warning shows once the cycle has ended, and not before."""
        self.open("ZDV.html#DEN")
        self.see("#expired")
        self.context.route("**/favicon.svg", lambda route: route.abort())  # no time from the server, so the computer's counts
        self.page.clock.fast_forward("48:00:00")
        self.page.reload()
        self.page.wait_for_selector("#expired:not([hidden])")
        self.assertIn("expired on 2026-12-24", self.texts("#expired")[0])


class TrafficTest(PageTest):
    """The weather, the session, and the aircraft on VATSIM."""

    def test_weather(self):
        """The wind shows beside the airport, with an arrow that points where it blows: from 340 degrees to 160."""
        self.open("ZDV.html#DEN")
        self.page.wait_for_selector("#wind:not([hidden])")
        self.see("#wind", "0853Z 34005KT A3012")
        turned = self.page.eval_on_selector("#wind svg", """(arrow) => { const { a, b } = new DOMMatrix(getComputedStyle(arrow).transform);
            return Math.round(Math.atan2(b, a) * 180 / Math.PI); }""")
        self.assertEqual(turned, 160)

    def test_session_and_aircraft(self):
        """A session with the center shows the inbound and departing aircraft, and the procedures they filed."""
        parked = pilot(latitude=39.8617, longitude=-104.6732, groundspeed=0, flight_plan={"departure": "KDEN", "arrival": "KCOS", "route": "PLAIN2"})
        # Just took off from DEN: not in the row's number of departing aircraft, but its departure stays highlighted.
        climbing = pilot(flight_plan={"departure": "KDEN", "arrival": "KCLE", "route": "PLAIN2 DCT"})
        far = pilot(latitude=42, flight_plan={"departure": "KDEN", "arrival": "KCLE", "route": "PLAIN2 DCT"})  # 125 miles away
        self.answers["data.vatsim.net"] = json.dumps({"pilots": [pilot(), pilot(), parked, climbing, far, pilot(latitude=10)]})
        self.open("ZDV.html#DEN")
        self.page.click("#session-button")
        self.page.click("#session-center button")
        self.page.click('#session-inbound label:has([value="both"])')
        self.page.click("#session-start")
        self.page.wait_for_selector(".tab-inbound")
        self.see('nav [data-airport="DEN"] .tab-inbound', "(↓2 ↑1)")
        self.see("#charts .filed-count", "↓2", "↑2")
        self.assertEqual(json.loads(self.saved("session.ZDV"))["positions"], ["ZDV"])
        self.assertNotIn("KCLE", self.saved("inbound-airports.ZDV"))  # only numbers are kept

    def test_other_websites_do_not_answer(self):
        """Without VATSIM, the charts are all there."""
        self.answers.clear()
        self.save({"artcc.session.ZDV": SESSION, "artcc.inbound": "both"})
        self.open("ZDV.html#DEN")
        self.wait_until(lambda: self.texts("#inbound-note"), "the note that VATSIM did not answer")
        self.assertEqual(len(self.texts("#charts h2")), 6)


class TabletTest(PageTest):
    """What only touch screens have."""

    touch = True

    def test_rotate(self):
        """Each press of Rotate turns the chart a quarter, it opens that way again, and the fourth puts it back."""
        self.context.add_init_script("Object.defineProperty(Navigator.prototype, 'pdfViewerEnabled', { get: () => true })")
        self.open("ZDV.html#DEN/iap/ils-or-loc-rwy-07")
        turned = lambda: self.page.get_attribute("#viewer .pdf:not(.kept)", "data-turned")
        for degrees in ("90", "180"):
            self.page.click("#turn-button")
            self.assertEqual(turned(), degrees)
        self.assertEqual(json.loads(self.saved("turned")), {"09077IL7.PDF": 180})
        self.page.reload()
        self.page.wait_for_selector("#turn-button")
        self.assertEqual(turned(), "180")
        self.page.click("#turn-button")
        self.page.click("#turn-button")
        self.assertIsNone(turned())
        self.assertIsNone(self.saved("turned"))


class OtherPagesTest(PageTest):
    """The map, the tools, the preferences and the ZDV site."""

    def test_map(self):
        """The map finds a VOR, a fix and an airport, and M on an airport's page opens it there."""
        self.open("map.html")
        for typed, found in (("DEN", "DENVER · VOR/DME"), ("baylr", "Fix"), ("kcos", "Airport")):
            self.page.fill("#search", typed)
            self.page.press("#search", "Enter")
            self.wait_until(lambda: found in self.texts("#found")[0], found)
        self.open("ZDV.html#DEN")
        with self.context.expect_page() as opened:
            self.page.keyboard.press("m")
        opened.value.wait_for_selector(".point-label")
        self.assertRegex(opened.value.url, r"map\.html#DEN/airport$")

    def test_map_icon(self):
        """The icon opens the map in a tab of its own, uses that tab again, and leaves a later page there no way back."""
        self.open("ZDV.html#DEN")
        with self.context.expect_page() as opened:
            self.page.click("#map-link")
        tab = opened.value
        self.wait_until(lambda: tab.url.endswith("#DEN/airport") and tab.locator("#found b").count(), "the map")
        self.page.click('[data-airport="COS"]')
        self.page.click("#map-link")
        self.wait_until(lambda: tab.url.endswith("#COS/airport"), "the map of COS in the same tab")
        self.assertEqual(len(self.context.pages), 2)
        tab.click("a[href='about.html']")
        tab.wait_for_url("**/about.html")
        self.assertTrue(tab.evaluate("window.opener === null"))

    def test_map_before_the_fixes(self):
        """The map shows and finds airports before its list of fixes is there, and a fix as soon as it is."""
        held = []
        self.context.route("**/data/fixes.js*", lambda route: held.append(route))
        self.open("map.html#DEN/airport", wait_until="domcontentloaded")
        self.page.wait_for_selector(".leaflet-tile-loaded")
        self.assertIn("DENVER INTL", self.texts("#found")[0])
        self.page.fill("#search", "baylr")
        self.page.press("#search", "Enter")
        self.see("#results", "Loading the list of fixes…")
        self.wait_until(lambda: held, "the request for the fixes")
        held.pop().continue_()
        self.wait_until(lambda: "BAYLR" in self.texts("#found")[0], "the fix")
        self.open("map.html#BAYLR", wait_until="domcontentloaded")  # nothing on the map until the place is known
        self.see("#found", "Looking for BAYLR…")
        self.wait_until(lambda: held, "the request for the fixes")
        held.pop().abort()
        self.page.wait_for_selector(".leaflet-tile-loaded")
        self.assertIn("could not load", self.texts("#found")[0])

    def test_tools(self):
        """The aircraft and the wake tools open, and answer."""
        self.open("ZDV.html")
        for place, typed, found in ((1, "b738", "737-800"), (2, "", "CWT")):
            self.page.click("#tools-button")
            self.page.click(f"#tools-menu > :nth-child({place})")
            self.page.wait_for_selector("#tool-body input")
            if typed:
                self.page.locator("#tool-body input").first.fill(typed)
            self.wait_until(lambda: found in self.page.inner_text("#tool-window"), found)

    def test_preferences_and_backup(self):
        """A choice is saved and used on the other pages, and a backup brings it back after everything was cleared."""
        self.open("preferences.html")
        self.page.click('label:has([name="colors"][value="light"])')
        self.page.click("#backup-make")
        backup = self.page.input_value("#backup-text")
        self.page.evaluate("localStorage.clear()")
        self.page.reload()
        self.page.fill("#backup-text", backup)
        self.page.click("#backup-restore")
        self.assertIsNone(self.saved("colors"))  # it asks first
        self.page.click("#restore-yes")
        self.wait_until(lambda: self.saved("colors") == "light", "the restored choice")
        self.open("ZDV.html#DEN")
        self.assertEqual(self.page.get_attribute("html", "data-colors"), "light")

    def test_the_zdv_site(self):
        """The site for one center has no menu of centers, and saves under names of its own."""
        self.site = "zdv"
        self.open("ZDV.html#DEN")
        self.assertFalse(self.page.is_visible("#center"))
        self.page.click("#charts .t-iap a.open")
        names = self.page.evaluate("Object.keys(localStorage)")
        self.assertTrue(names and all(name.startswith("artcc-zdv.") for name in names), names)


class LayoutTest(PageTest):
    """Every page at the width of a phone, a tablet and a computer."""

    PAGES = ("index.html", "ZDV.html#DEN", "map.html#DEN", "preferences.html", "about.html")

    def test_fits_and_has_names(self):
        """No page scrolls sideways, and a screen reader gets a name for every button, link and box."""
        for width in (390, 820, 1280):
            self.page.set_viewport_size({"width": width, "height": 850})
            for path in self.PAGES:
                with self.subTest(path=path, width=width):
                    self.open(path)
                    self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)
                    self.assertEqual(self.page.evaluate("""[...document.querySelectorAll("button, a[href], input, select, textarea")]
                        .filter((node) => node.checkVisibility() && !(node.innerText?.trim() || node.ariaLabel || node.title
                          || node.getAttribute("aria-labelledby") || node.labels?.length || node.querySelector("img[alt]:not([alt=''])")))
                        .map((node) => node.outerHTML.slice(0, 200))"""), [])
                    self.assertEqual(self.page.locator("html[lang=en]").count(), 1)
