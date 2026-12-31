"""How long pages and clicks take, on a site as large as the real one.

The limits are far above what an ordinary computer needs (in brackets), because GitHub's computers are slow and busy at
times. They are there to catch a change that makes something many times slower, not one that adds a few milliseconds.
"""

import time

from tests.browser.base import PageTest

# Runs one action, and answers once the page has drawn the result. Pins are drawn a moment after the click.
RUN = """async ([selector, typed]) => {
  const node = document.querySelector(selector);
  if (typed === null) node.click(); else { node.value = typed; node.dispatchEvent(new Event("input")); }
  for (let i = 0; i < 2; i++) await new Promise((done) => { const { port1, port2 } = new MessageChannel(); port1.onmessage = done; port2.postMessage(0); });
  document.body.offsetHeight;
}"""


class SpeedTest(PageTest):
    """The limits. Each action counts with its best time of six, so that one busy moment does not matter."""

    site = "large"

    def limit(self, milliseconds: int, *actions: tuple[str, str | None]):
        """Fail if every one of the actions, done in turn, takes longer than this. Text is typed, and None means a click."""
        times = []
        for selector, typed in actions * (6 // len(actions)):
            start = time.perf_counter()
            self.page.evaluate(RUN, [selector, typed])
            times.append((time.perf_counter() - start) * 1000)
        print(f"{min(times):.0f} ms of {milliseconds}", end=" ", flush=True)
        self.assertLess(min(times), milliseconds, actions)

    def test_pages(self):
        """A page is ready within 3 seconds (0.1 to 0.3), without a delay from the network."""
        for path in ("ZDV.html", "ZDV.html#DEN", "ZOB.html", "index.html", "map.html", "preferences.html"):
            times = []
            for _ in range(2):
                start = time.perf_counter()
                self.open(path)
                times.append(time.perf_counter() - start)
            with self.subTest(path=path):
                self.assertLess(min(times), 3)

    def test_clicks(self):
        """An airport and a chart open, and a pin is set, within a quarter of a second (20 ms), also with 300 pins."""
        for pins in (0, 300):
            self.open("ZDV.html#DEN")
            self.page.evaluate("""(count) => localStorage.setItem("artcc.pins", JSON.stringify([...document.querySelectorAll('[data-airport^="B"]')]
                .slice(0, count).map((tab) => ({ center: "ZDV", airport: tab.dataset.airport, type: "iap", name: "RNAV (GPS) RWY 01" }))))""", pins)
            self.page.reload()
            with self.subTest(pins=pins):
                self.limit(250, ('[data-airport="COS"]', None), ('[data-airport="DEN"]', None))
                self.limit(250, ("#charts .chart:nth-child(3) a.open", None), ("#charts .chart:nth-child(4) a.open", None))
                self.limit(250, ("#charts .set-pin", None))

    def test_typing(self):
        """A key in the search and in the box that finds a chart takes less than 150 ms (5 ms)."""
        self.open("ZDV.html#DEN")
        self.page.fill("#search", "b")  # loads the list of all airports
        self.page.wait_for_selector("#results a")
        for typed in ("b", "bcd", "saint"):
            self.limit(150, ("#search", typed))
        self.page.fill("#search", "")
        self.limit(150, ("#find", "ils"), ("#find", ""))
