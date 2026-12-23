"use strict";
(() => {
  const CENTER = document.body.dataset.center;
  const SHORT_PIN_MS = 12 * 60 * 60 * 1000;
  // SAVED, from head.html, starts the name of everything saved in the browser.
  const PIN_KEY = `${SAVED}pins`;
  const RECENT_KEY = `${SAVED}recent`;
  const ORDER_KEY = `${SAVED}center-order`;
  const RECENT_SHOWN = 8;
  const RECENT_KEPT = 30; // for each center: spares, to fill the gap when a recent chart gets pinned
  const $ = (id) => document.getElementById(id);
  const phone = matchMedia("(max-width: 760px)");

  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  // Storage can be switched off in the browser. The site then works without memory.
  const store = {
    get(key) { try { return localStorage.getItem(key); } catch { return null; } },
    set(key, value) { try { localStorage.setItem(key, value); } catch { /* not saved */ } },
  };

  const scripts = {};
  const loadScript = (src) => scripts[src] ??= new Promise((resolve, reject) => {
    const node = make("script");
    node.src = src;
    node.onload = resolve;
    node.onerror = () => { delete scripts[src]; reject(new Error(`could not load ${src}`)); };
    document.head.append(node);
  });
  const chartsOf = async (center) => {
    if (!window.CHARTS[center]) await loadScript(`data/${center}.js`);
    return window.CHARTS[center];
  };

  // ---- Chart identity ----
  // Departures and arrivals carry a revision number in their name (AALLE FOUR).
  // Leaving it out lets links and pins follow a chart into the next revision.
  const REVISION = /\s(ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE)(?=\s*(\(|,|$))/;
  const stableName = (type, name) => type === "dp" || type === "star" ? name.replace(REVISION, "") : name;
  const slug = (type, name) => stableName(type, name).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const hashOf = (airport, chart) => `#${airport}` + (chart ? `/${chart[0]}/${slug(chart[0], chart[1])}` : "");
  const findChart = (airport, type, name) => {
    const charts = airport?.charts.filter((c) => c[0] === type) ?? [];
    return charts.find((c) => c[1] === name) ?? charts.find((c) => slug(type, c[1]) === slug(type, name));
  };

  // ---- Airport codes ----
  // Pins, links and data always use the FAA identifier. Only what is shown changes.
  // Each center has its own setting, which also applies to its airports in pins and search.
  // Until someone uses the switch there, it follows the default from the Preferences page.
  const CODES_KEY = `${SAVED}codes.`;
  const DEFAULT_CODES_KEY = `${SAVED}default-codes`;
  const codesFor = (center) => (store.get(CODES_KEY + center) ?? store.get(DEFAULT_CODES_KEY)) === "icao" ? "icao" : "faa";
  const codeOf = (center, id, icao = window.CHARTS[center]?.[id]?.icao) =>
    codesFor(center) === "icao" && icao ? icao : id;

  function drawCodes() {
    const codes = codesFor(CENTER);
    document.querySelectorAll("[data-codes]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.codes === codes)));
    document.querySelectorAll("[data-airport]").forEach((tab) => { tab.textContent = codeOf(CENTER, tab.dataset.airport); });
    if (airportId) {
      document.title = `${codeOf(CENTER, airportId)} · ${CENTER}`;
      drawHeading();
    }
    drawEcho();
    const shown = document.querySelector("#viewer .title span");
    if (shown && openChart) shown.textContent = chartTitle();
    drawPins();
  }
  document.querySelectorAll("[data-codes]").forEach((button) => {
    button.onclick = () => { store.set(CODES_KEY + CENTER, button.dataset.codes); drawCodes(); };
  });

  // ---- Current page state ----
  let airportId = null;
  let openChart = null; // { center, airport, chart }
  let filter = "all";
  const chartTitle = () => `${codeOf(openChart.center, openChart.airport)} ${openChart.chart[1]}`;
  const sameChart = (a, center, airport, chart) =>
    a && a.center === center && a.airport === airport && a.chart[0] === chart[0] && a.chart[1] === chart[1];

  function showAirport(id) {
    const airport = window.CHARTS[CENTER][id];
    if (!airport) return false;
    if (id !== airportId) filter = "all";
    airportId = id;
    document.title = `${codeOf(CENTER, id)} · ${CENTER}`;
    document.querySelectorAll("[data-airport]").forEach((tab) => {
      const active = tab.dataset.airport === id;
      tab.classList.toggle("active", active);
      if (active) tab.setAttribute("aria-current", "true"); else tab.removeAttribute("aria-current");
    });
    addEcho(id);
    drawHeading();
    drawFilters();
    drawCharts();
    $("list").scrollTop = 0;
    return true;
  }

  function drawHeading() {
    const tab = document.querySelector(`[data-airport="${CSS.escape(airportId)}"]`);
    const airspace = [...tab.classList].find((name) => name.startsWith("class-"));
    $("heading").replaceChildren(make("span", airspace, codeOf(CENTER, airportId)), ` - ${window.CHARTS[CENTER][airportId].name}`);
    $("heading").hidden = false;
  }

  function drawFilters() {
    const present = new Set(window.CHARTS[CENTER][airportId].charts.map((c) => c[0]));
    const box = $("filters");
    box.hidden = present.size < 2;
    box.replaceChildren(...[["all", "All"], ...Object.entries(SITE.types).filter(([t]) => present.has(t))].map(([type, label]) => {
      const button = make("button", "", label);
      button.setAttribute("aria-pressed", String(type === filter));
      button.onclick = () => { filter = type; drawFilters(); drawCharts(); };
      return button;
    }));
  }

  function drawCharts() {
    if (!airportId) return;
    const pins = readPins();
    $("charts").replaceChildren(...window.CHARTS[CENTER][airportId].charts
      .filter((c) => filter === "all" || c[0] === filter)
      .map((chart) => {
        const [type, name] = chart;
        const box = make("div", `chart t-${type}`);
        if (name.length > 32) box.classList.add("long-name");
        if (sameChart(openChart, CENTER, airportId, chart)) box.classList.add("active");
        const open = make("button", "open", name);
        open.onclick = () => view(CENTER, airportId, chart);
        box.append(open, pinButton(pins, chart));
        return box;
      }));
  }

  function view(center, airport, chart) {
    const url = SITE.base + encodeURIComponent(chart[2]);
    // Phones cannot show a PDF inside a page, so the chart gets its own tab.
    if (phone.matches) window.open(url, "_blank", "noopener");
    openChart = { center, airport, chart };
    if (center === CENTER && airport === airportId) history.replaceState(null, "", hashOf(airport, chart));
    addRecent(center, airport, chart);
    drawViewer();
    drawCharts();
    drawPins();
  }

  // ---- Turned charts ----
  // Each turned chart is saved as { file name: degrees }. The FAA keeps a chart's file name from cycle to cycle.
  const TURNED_KEY = `${SAVED}turned`;
  const ONE_PAGE = ["apd", "star", "iap", "dp", "dau"]; // the others can have more pages, which a turned chart cannot show
  const MAX_ZOOM = 6;
  function readTurned() {
    let turned;
    try { turned = JSON.parse(store.get(TURNED_KEY)); } catch { /* unreadable, start again */ }
    return turned && typeof turned === "object" && !Array.isArray(turned) ? turned : {};
  }
  const turnOf = ([type, , file]) => {
    const degrees = readTurned()[file];
    return ONE_PAGE.includes(type) && [90, 180, 270].includes(degrees) ? degrees : 0;
  };
  function turnChart([, , file], degrees) {
    const turned = readTurned();
    if (degrees) turned[file] = degrees; else delete turned[file];
    store.set(TURNED_KEY, JSON.stringify(turned));
    drawViewer(degrees);
    document.querySelector("#viewer .turn").focus();
  }

  // The page cannot reach the browser's PDF viewer to turn a chart in it. So it turns the whole viewer,
  // hides the viewer's sideways toolbar, and does the zooming and scrolling itself.
  function turnedChart(pdf, degrees) {
    const sheet = make("div", "sheet");
    const box = make("div", `turned${degrees === 180 ? "" : " sideways"}`);
    let zoom = 1;
    const zoomBy = (factor, x = box.clientWidth / 2, y = box.clientHeight / 2) => {
      const left = (box.scrollLeft + x) / sheet.offsetWidth;
      const top = (box.scrollTop + y) / sheet.offsetHeight;
      zoom = Math.min(MAX_ZOOM, Math.max(1, zoom * factor));
      sheet.style.setProperty("--zoom", zoom);
      box.scrollTo(left * sheet.offsetWidth - x, top * sheet.offsetHeight - y); // keep the same spot in place
    };
    pdf.data += "#toolbar=0&navpanes=0&view=Fit";
    pdf.style.setProperty("--turn", `${degrees}deg`);
    box.tabIndex = 0;
    sheet.append(pdf);
    box.append(sheet);
    box.addEventListener("wheel", (event) => {
      if (!event.ctrlKey) return; // plain scrolling
      event.preventDefault();
      const { left, top } = box.getBoundingClientRect();
      zoomBy(Math.exp(-Math.max(-120, Math.min(120, event.deltaY)) / 500), event.clientX - left, event.clientY - top);
    }, { passive: false });
    box.onpointerdown = (event) => { if (event.button === 0 && event.pointerType === "mouse") box.setPointerCapture(event.pointerId); };
    box.onpointermove = (event) => { if (box.hasPointerCapture(event.pointerId)) box.scrollBy(-event.movementX, -event.movementY); };
    const zoomButton = (text, label, factor) => {
      const button = make("button", "", text);
      button.title = label;
      button.setAttribute("aria-label", label);
      button.onclick = () => zoomBy(factor);
      return button;
    };
    return [box, zoomButton("−", "Zoom out", 0.8), zoomButton("+", "Zoom in", 1.25)];
  }

  function drawViewer(degrees = turnOf(openChart.chart)) {
    const { chart } = openChart;
    const url = SITE.base + encodeURIComponent(chart[2]);
    const title = make("div", "title");
    title.append(make("span", "", chartTitle()));
    const link = make("a", "", "Open at FAA");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener";
    title.append(link);
    const pdf = make("object");
    pdf.type = "application/pdf";
    pdf.data = url;
    pdf.setAttribute("aria-label", chartTitle());
    pdf.append(make("p", "", "This browser cannot show the chart here. Use the link above to open it at the FAA."));
    const [shown, ...zoomButtons] = degrees ? turnedChart(pdf, degrees) : [pdf];
    if (ONE_PAGE.includes(chart[0])) {
      const turn = make("button", "turn", "Rotate");
      turn.title = "Turn the chart to the right. It opens this way from now on";
      turn.onclick = () => turnChart(chart, (degrees + 90) % 360);
      link.before(...zoomButtons, turn);
    }
    $("viewer").replaceChildren(title, shown);
  }

  // ---- Pins ----
  // A pin is { center, airport, type, name, expires }. No expiry means long-term.
  function readList(key) {
    let list;
    try { list = JSON.parse(store.get(key)); } catch { /* unreadable, start again */ }
    return Array.isArray(list) ? list.filter((p) => p && SITE.centers[p.center]) : [];
  }
  const readPins = () => readList(PIN_KEY).filter((p) => !p.expires || p.expires > Date.now());
  const pinMatches = (p, center, airport, type, name) =>
    p.center === center && p.airport === airport && p.type === type && slug(type, p.name) === slug(type, name);

  function writePins(pins) {
    store.set(PIN_KEY, JSON.stringify(pins));
    drawCharts();
    drawPins();
  }

  const shortPin = (center, airport, type, name) => ({ center, airport, type, name, expires: Date.now() + SHORT_PIN_MS });

  // ---- Recent charts ----
  // The last charts opened in this center, except pinned ones: { center, airport, type, name, opened, added }.
  // Each center keeps its own, with no time limit.
  // "opened" decides which are shown. "added" keeps each one in place while it is shown,
  // so that going back and forth between two charts does not shuffle the row.
  function shownRecents(pins) {
    return readList(RECENT_KEY)
      .filter((r) => r.center === CENTER && findChart(window.CHARTS[CENTER][r.airport], r.type, r.name)) // skip withdrawn charts
      .filter((r) => !pins.some((p) => pinMatches(p, r.center, r.airport, r.type, r.name)))
      .sort((a, b) => b.opened - a.opened).slice(0, RECENT_SHOWN)
      .sort((a, b) => b.added - a.added);
  }
  function addRecent(center, airport, [type, name]) {
    const now = Date.now();
    const same = (r) => pinMatches(r, center, airport, type, name);
    const added = shownRecents(readPins()).find(same)?.added ?? now;
    const recents = readList(RECENT_KEY);
    const others = recents.filter((r) => r.center === center && !same(r)).sort((a, b) => b.opened - a.opened);
    store.set(RECENT_KEY, JSON.stringify([
      { center, airport, type, name, opened: now, added },
      ...others.slice(0, RECENT_KEPT - 1),
      ...recents.filter((r) => r.center !== center),
    ]));
  }

  // Each click moves a chart on: not pinned, short-term, long-term, not pinned.
  function cyclePin([type, name]) {
    const pins = readPins();
    const at = pins.findIndex((p) => pinMatches(p, CENTER, airportId, type, name));
    if (at < 0) pins.push(shortPin(CENTER, airportId, type, name));
    else if (pins[at].expires) pins[at] = { ...pins[at], expires: null };
    else pins.splice(at, 1);
    writePins(pins);
  }

  const PIN_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 1.5h6l-1 5 2.5 3h-9l2.5-3zM8 9.5v5"/></svg>';
  function pinButton(pins, chart) {
    const [type, name] = chart;
    const pin = pins.find((p) => pinMatches(p, CENTER, airportId, type, name));
    const state = !pin ? "" : pin.expires ? "short" : "long";
    const label = { "": "Pin for 12 hours", short: "Pinned for 12 hours. Click to keep it", long: "Pinned until removed. Click to remove" }[state];
    const button = make("button", `set-pin ${state && "on"} ${state}`);
    button.title = label;
    button.setAttribute("aria-label", `${name}: ${label}`);
    button.innerHTML = PIN_ICON;
    button.onclick = () => {
      const id = slug(type, name);
      cyclePin(chart);
      // The list was redrawn, so give keyboard users their place back.
      [...document.querySelectorAll(".chart")].find((b) => slug(type, b.firstChild.textContent) === id && b.classList.contains(`t-${type}`))?.lastChild.focus();
    };
    return button;
  }

  function clearButton() {
    const clear = make("button", "", "Clear short-term");
    clear.id = "clear-short";
    clear.onclick = () => writePins(readPins().filter((p) => !p.expires));
    return clear;
  }

  let pinDraw = 0;
  async function drawPins() {
    const draw = ++pinDraw;
    const pins = readPins();
    const recents = shownRecents(pins);
    const centers = [...new Set(pins.map((p) => p.center))];
    const failed = new Set();
    await Promise.all(centers.map((c) => chartsOf(c).catch(() => failed.add(c))));
    if (draw !== pinDraw) return; // a newer redraw has started

    const nodes = pins.map((pin) => {
      const chart = failed.has(pin.center) ? undefined : findChart(window.CHARTS[pin.center][pin.airport], pin.type, pin.name);
      const box = make("span", `pin t-${pin.type} ${pin.expires ? "short" : "long"}`);
      const open = make("button");
      open.append(make("b", "", codeOf(pin.center, pin.airport)), ` ${chart ? chart[1] : pin.name}`);
      if (pin.expires) {
        const hours = Math.max(1, Math.ceil((pin.expires - Date.now()) / 3600000));
        open.append(" ", make("small", "", `${hours}h`));
      }
      if (chart) {
        open.title = pin.expires ? "Short-term pin" : "Long-term pin";
        open.onclick = () => view(pin.center, pin.airport, chart);
        if (sameChart(openChart, pin.center, pin.airport, chart)) box.classList.add("active");
      } else {
        const why = failed.has(pin.center) ? "Could not load this chart. Reload the page to try again."
          : `${pin.airport} ${pin.name} is not in FAA cycle ${SITE.cycle}. It may have been withdrawn or renamed.`;
        box.classList.add("gone");
        open.title = why;
        open.onclick = () => { openChart = null; $("viewer").replaceChildren(make("p", "hint", why)); drawCharts(); drawPins(); };
      }
      const remove = make("button", "", "×");
      remove.title = "Remove pin";
      remove.setAttribute("aria-label", `Remove pin: ${pin.airport} ${pin.name}`);
      remove.onclick = () => writePins(readPins().filter((p) => !pinMatches(p, pin.center, pin.airport, pin.type, pin.name)));
      box.append(open, remove);
      return box;
    });
    const recentNodes = recents.map(({ center, airport, type, name }) => {
      const chart = findChart(window.CHARTS[center][airport], type, name);
      const box = make("span", `pin recent t-${type}`);
      if (sameChart(openChart, center, airport, chart)) box.classList.add("active");
      const open = make("button");
      open.append(make("b", "", codeOf(center, airport)), ` ${chart[1]}`);
      open.title = "Recently opened";
      open.onclick = () => view(center, airport, chart);
      const keep = make("button", "set-pin");
      keep.title = "Pin for 12 hours";
      keep.setAttribute("aria-label", `Pin for 12 hours: ${airport} ${chart[1]}`);
      keep.innerHTML = PIN_ICON;
      keep.onclick = () => writePins([...readPins(), shortPin(center, airport, type, chart[1])]);
      box.append(open, keep);
      return box;
    });
    if (pins.some((p) => p.expires)) nodes.push(clearButton());
    $("pins").replaceChildren(...nodes);
    $("pins").hidden = nodes.length === 0;
    $("recent").replaceChildren(...recentNodes);
    $("recent").hidden = recentNodes.length === 0;
  }

  // ---- Search ----
  const results = $("results");
  async function search() {
    const query = $("search").value.trim().toUpperCase();
    if (!query) { results.hidden = true; return; }
    try { await loadScript("data/airports.js"); } catch {
      results.replaceChildren(make("p", "", "Search could not load. Reload the page to try again."));
      results.hidden = false;
      return;
    }
    if (query !== $("search").value.trim().toUpperCase()) return;
    // An exact identifier comes first wherever it is, then airports in this center.
    const rank = ([id, icao, name, city]) =>
      id === query || icao === query ? 0 : id.startsWith(query) || icao.startsWith(query) ? 1
        : city.startsWith(query) || name.startsWith(query) ? 2 : `${city} ${name}`.includes(query) ? 3 : 9;
    const found = window.AIRPORTS.map((a) => [rank(a), a]).filter(([r]) => r < 9)
      .sort(([r, a], [s, b]) => (r > 0) - (s > 0) || (a[5] !== CENTER) - (b[5] !== CENTER) || r - s || (a[6] < b[6] ? -1 : a[6] > b[6] ? 1 : 0)).slice(0, 12);
    results.replaceChildren(...found.map(([, [id, icao, name, city, state, center, airspace]], i) => {
      const link = make("a", i === 0 ? "selected" : "");
      link.href = `${center}.html#${id}`;
      link.append(make("span", `class-${airspace.toLowerCase()}`, codeOf(center, id, icao)), ` ${name} `,
        make("small", "", [`${city}, ${state}`, icao && (codeOf(center, id, icao) === id ? icao : id), center].filter(Boolean).join(" · ")));
      link.onclick = closeSearch;
      return link;
    }));
    if (!found.length) results.append(make("p", "", "No airport with charts matches."));
    results.hidden = false;
  }
  function closeSearch() { $("search").value = ""; results.hidden = true; }
  $("search").oninput = search;
  $("search").onkeydown = (event) => {
    const links = [...results.querySelectorAll("a")];
    const at = links.findIndex((a) => a.classList.contains("selected"));
    if (event.key === "Escape") closeSearch();
    else if (event.key === "Enter") links[at]?.click();
    else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && links.length) {
      event.preventDefault();
      links[at]?.classList.remove("selected");
      links[(at + (event.key === "ArrowDown" ? 1 : links.length - 1)) % links.length].classList.add("selected");
    }
  };
  document.addEventListener("click", (event) => { if (!event.target.closest(".search")) results.hidden = true; });

  // ---- Airport rows, links and page start ----
  function toggleEcho(open) {
    if (!$("echo-toggle")) return;
    $("echo").hidden = !open;
    $("echo-toggle").setAttribute("aria-expanded", String(open));
  }
  $("echo-toggle")?.addEventListener("click", () => toggleEcho($("echo").hidden));
  function pickAirport(id) {
    if (id === airportId) return;
    history.pushState(null, "", hashOf(id));
    showAirport(id);
  }
  document.querySelectorAll("[data-airport]").forEach((tab) => { tab.onclick = () => pickAirport(tab.dataset.airport); });

  // Before the ECHO button: this center's pinned ECHO airports, then the last ones opened. Both are in
  // the order of the full ECHO list, where codes that start with a number come last.
  // Recent ones are stored newest first. A pin is { airport, expires }, with no expiry if long-term.
  const ECHO_KEY = `${SAVED}echo.${CENTER}`;
  const ECHO_PIN_KEY = `${SAVED}echo-pins.${CENTER}`;
  const ECHO_SHOWN = 6;
  const ECHO_KEPT = 30; // spares, to fill the gap when a recent airport gets pinned
  const isEcho = (id) => typeof id === "string" && Boolean(document.querySelector(`#echo [data-airport="${CSS.escape(id)}"]`));
  function readEcho(key) {
    let list;
    try { list = JSON.parse(store.get(key)); } catch { /* unreadable, start again */ }
    return Array.isArray(list) ? list : [];
  }
  const recentEcho = () => readEcho(ECHO_KEY).filter(isEcho);
  const echoPins = () => readEcho(ECHO_PIN_KEY).filter((p) => isEcho(p?.airport) && (!p.expires || p.expires > Date.now()));
  function addEcho(id) {
    if (isEcho(id)) {
      store.set(ECHO_KEY, JSON.stringify([id, ...recentEcho().filter((other) => other !== id)].slice(0, ECHO_KEPT)));
      if (!recentEcho().includes(id)) toggleEcho(true); // storage is off, so show it in the full list
    }
    drawEcho();
  }
  // Each click moves an airport on, as with charts: not pinned, short-term, long-term, not pinned.
  $("pin-airport").onclick = () => {
    const pins = echoPins();
    const at = pins.findIndex((p) => p.airport === airportId);
    if (at < 0) pins.push({ airport: airportId, expires: Date.now() + SHORT_PIN_MS });
    else if (pins[at].expires) pins[at] = { airport: airportId, expires: null };
    else pins.splice(at, 1);
    store.set(ECHO_PIN_KEY, JSON.stringify(pins));
    drawEcho();
  };
  function drawEcho() {
    const box = $("echo-recent");
    if (!box) return; // no ECHO airports in this center
    const pins = echoPins();
    const hoursLeft = (pin) => Math.max(1, Math.ceil((pin.expires - Date.now()) / 3600000));
    const focused = box.contains(document.activeElement) ? document.activeElement.dataset.airport : null;
    const tabOf = (id, pin) => {
      const tab = make("button", "tab class-e", codeOf(CENTER, id));
      tab.dataset.airport = id;
      tab.title = window.CHARTS[CENTER][id].name;
      if (pin) tab.title += pin.expires ? `. Pinned, ${hoursLeft(pin)}h left` : ". Pinned until removed";
      if (id === airportId) { tab.classList.add("active"); tab.setAttribute("aria-current", "true"); }
      tab.onclick = () => pickAirport(id);
      return tab;
    };
    const order = [...document.querySelectorAll("#echo [data-airport]")].map((tab) => tab.dataset.airport);
    const asListed = (a, b) => order.indexOf(a.dataset.airport) - order.indexOf(b.dataset.airport);
    const tabs = [
      ...pins.map((pin) => tabOf(pin.airport, pin)).sort(asListed),
      ...recentEcho().filter((id) => !pins.some((p) => p.airport === id)).slice(0, ECHO_SHOWN).map((id) => tabOf(id)).sort(asListed),
    ];
    box.replaceChildren(...tabs);
    tabs.find((tab) => tab.dataset.airport === focused)?.focus();

    const button = $("pin-airport");
    const pin = pins.find((p) => p.airport === airportId);
    button.hidden = !isEcho(airportId);
    button.className = `set-pin ${!pin ? "" : pin.expires ? "on short" : "on long"}`;
    button.innerHTML = PIN_ICON;
    button.append(!pin ? "Pin airport" : pin.expires ? `Pinned ${hoursLeft(pin)}h` : "Pinned");
    button.title = !pin ? "Pin for 12 hours" : pin.expires ? "Pinned for 12 hours. Click to keep it" : "Pinned until removed. Click to remove";
  }
  function drawCenterMenu() {
    const byName = store.get(ORDER_KEY) === "name";
    const label = ([id, name]) => byName ? `${name} ${id}` : `${id} ${name}`;
    const options = Object.entries(SITE.centers).map((center) => new Option(label(center), center[0]));
    options.sort((a, b) => a.text < b.text ? -1 : 1);
    $("center").replaceChildren(...options);
    $("center").value = CENTER; // browsers may restore an old choice on Back
  }
  $("center").onchange = (event) => { location.href = `${event.target.value}.html`; };

  function openFromLink() {
    let parts;
    try { parts = decodeURIComponent(location.hash.slice(1)).split("/"); } catch { return; }
    const [code, type, name] = parts;
    if (!code) return;
    const airports = window.CHARTS[CENTER];
    const id = airports[code.toUpperCase()] ? code.toUpperCase()
      : Object.keys(airports).find((key) => airports[key].icao === code.toUpperCase()) ?? code;
    if (!showAirport(id)) {
      $("charts").replaceChildren(make("p", "hint", `${id} is not in ${CENTER}, or has no charts. Try the search.`));
      return;
    }
    if (!type) return;
    const chart = window.CHARTS[CENTER][airportId].charts.find((c) => c[0] === type && slug(c[0], c[1]) === name);
    if (!chart) $("viewer").replaceChildren(make("p", "hint", `That chart is not in FAA cycle ${SITE.cycle}. It may have been withdrawn or renamed.`));
    else if (!phone.matches) view(CENTER, airportId, chart);
  }

  function checkExpiry() {
    const late = Date.now() >= Date.parse(SITE.end);
    $("cycle").classList.toggle("outside", late || Date.now() < Date.parse(SITE.start));
    $("expired").hidden = !late;
    if (late) $("expired").textContent = `These charts expired on ${SITE.end.slice(0, 10)}. Do not rely on them until the site updates.`;
  }

  window.addEventListener("hashchange", openFromLink);
  window.addEventListener("popstate", () => { if (!location.hash) location.reload(); });
  // Something stored may have changed: in another tab, or on the Preferences page before going Back.
  const drawStored = () => { drawCenterMenu(); drawCharts(); drawCodes(); };
  window.addEventListener("storage", (event) => { if (event.key !== `${SAVED}center`) drawStored(); });
  window.addEventListener("pageshow", (event) => { if (event.persisted) drawStored(); });
  setInterval(() => { checkExpiry(); drawCharts(); drawPins(); drawEcho(); }, 5 * 60 * 1000);

  store.set(`${SAVED}center`, CENTER);
  drawCenterMenu();
  checkExpiry();
  openFromLink();
  drawCodes();
})();
