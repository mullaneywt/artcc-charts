"use strict";
// The VOR and fix map. The page is templates/map.html, and its looks are under "VOR and fix map" in style.css.
//
// Leaflet (leaflet.js, not our own code) draws the map: https://leafletjs.com/reference.html
// shared.js has make, store, announce, linkText, plainText and shortenWords.
//
// THE DATA is in data/map.js and data/fixes.js, written by render.py, with the parts read by position:
//   MAP_LAYERS   the maps, as in config.py: [code, name, address, smallest zoom, largest zoom, zoom to start at, credit, page about it]
//   NAVAIDS      VORs and the like: [code, type, name, signal, latitude, longitude, place, center, shut down]
//   AIRPORT_PLACES   [code, ICAO code or "", name, latitude, longitude, center, city and state]
//   FIXES        [code, latitude, longitude, center]
// The 70,000 fixes are in data/fixes.js, 850 kB, so that the map does not wait for them. See "The fixes".
// Navaids and fixes cover the whole country, also on a site for one center. The airports are those of the site.
// The map icon beside an airport's name on the chart pages opens an address like map.html#DEN/airport.
(() => {
  // The map icon opens this page in a tab that the chart page can use again, which "noopener" would prevent. Another page
  // opened in this tab later must have no way back to the chart page, so a click on a link away from here drops it. Not
  // sooner, because Safari would then open a new tab for each airport.
  document.addEventListener("click", ({ target }) => {
    const link = target.closest?.("a[href]");
    if (link && !link.getAttribute("href").startsWith("#")) window.opener = null;
  }, true);
  const byId = (id) => document.getElementById(id);
  const LAYER_KEY = `${STORAGE_PREFIX}map-layer`; // the map chosen last
  const DEFAULT_LAYER = "low";
  const ENROUTE_LAYERS = ["low", "high"]; // an airport opens on one of these. See useEnrouteChart
  const DEFAULT_CENTER = "ZDV"; // where the map starts, until a center's page was opened
  const DENVER = [39.81, -104.66]; // the same, if there is no data
  const MAX_RESULTS = 12; // lines in the list
  const FAA_TILES = "arcgis.com/tiles/"; // in the addresses of the FAA's charts
  const FIXES_FAILED = "The list of fixes could not load. Reload the page to try again.";
  const FIXES_WAIT_MS = 3000; // the fixes load once the pictures are there, or after this
  const EDITION_DAYS = 63; // the FAA replaces its sectionals and enroute charts every 56 days, give or take a few

  // Both kinds of point in one form. A fix has only a code, a place and a center.
  const navaids = (window.NAVAIDS ?? []).map(([id, type, name, signal, latitude, longitude, place, center, shut]) =>
    ({ id, type, name, signal, at: [latitude, longitude], place, center, shut }));
  let fixes = []; // filled by loadFixes
  const airports = (window.AIRPORT_PLACES ?? []).map(([id, icao, name, latitude, longitude, center, place]) =>
    ({ id, icao, type: "Airport", name, place, at: [latitude, longitude], center }));

  // ---- The map and its layers ----
  // OpenStreetMap refuses a page opened from a folder, because it cannot see which site asks.
  const layers = window.MAP_LAYERS.map(([code, name, url, min, max, zoom, credit, about]) => ({ code, name, url, min, max, zoom, credit, about }))
    .filter(({ code }) => code !== "street" || location.protocol !== "file:");
  const findLayer = (code) => layers.find((layer) => layer.code === code);
  let layer = findLayer(store.get(LAYER_KEY)) ?? findLayer(DEFAULT_LAYER);
  let tiles; // the pictures on the map now
  let shown; // the VOR, fix or airport on the map, if any

  const map = L.map("map", { zoomControl: false });
  L.control.zoom({ position: "topright" }).addTo(map);
  // Leaflet's scale has meters and miles, so this puts nautical miles in place of the meters.
  const NauticalScale = L.Control.Scale.extend({
    _updateMetric(meters) {
      const most = meters / 1852;
      const round = [500, 200, 100, 50, 20, 10, 5, 2, 1, 0.5, 0.2, 0.1, 0.05].find((miles) => miles <= most) ?? most;
      this._updateScale(this._mScale, `${round} NM`, round / most);
    },
  });
  new NauticalScale({ position: "bottomleft", imperial: false, maxWidth: 140 }).addTo(map);
  map.attributionControl.setPrefix(false);
  // The point, as a ring that shows on light and dark maps, with its code beside it.
  const marks = L.layerGroup().addTo(map);

  // The credit goes in the corner of the map. Leaflet takes it as HTML, but it is our own text from config.py.
  const creditOf = ({ credit, about }) => {
    const link = make("a", "", credit);
    link.href = about;
    link.target = "_blank";
    link.rel = "noopener";
    return link.outerHTML;
  };

  // Puts another map under the point, at the same place, and as near to the same zoom as it has pictures for.
  function showLayer(next) {
    const before = tiles && { center: map.getCenter(), zoom: map.getZoom() };
    tiles?.remove();
    layer = next;
    byId("map-problem").hidden = true;
    // One step further in than the pictures go, enlarged. Not further out, which would load very many of them.
    map.setMinZoom(0).setMaxZoom(layer.max + 1);
    if (before) map.setView(before.center, Math.min(Math.max(before.zoom, layer.min), layer.max), { animate: false });
    map.setMinZoom(layer.min);
    // The FAA made its pictures for the smaller zooms by leaving out dots, which breaks up lines and letters. So its
    // charts use the pictures of one zoom further in, at half their size: four times as many, but much easier to read.
    // At the largest zoom there are none further in, and those are shown at full size.
    const finer = layer.url.includes(FAA_TILES) ? 1 : 0;
    tiles = L.tileLayer(layer.url, {
      tileSize: 256 / 2 ** finer, zoomOffset: finer,
      maxZoom: layer.max + 1, maxNativeZoom: layer.max - finer, minZoom: layer.min, attribution: creditOf(layer),
      // Pages otherwise do not say where they are (see head.html), but OpenStreetMap requires the site's name.
      // This sends the name of the site alone, and not the page or the fix.
      referrerPolicy: layer.code === "street" ? "strict-origin" : "no-referrer",
    });
    watchTiles(tiles, layer);
    tiles.addTo(map);
    for (const input of byId("layers").querySelectorAll("input")) input.checked = input.value === layer.code;
    showEdition(tiles, layer);
  }

  // Says so when none of the pictures in view could be loaded.
  function watchTiles(watched, { name }) {
    let loaded = 0, failed = 0;
    watched.on("loading", () => { loaded = failed = 0; });
    watched.on("tileload", () => { loaded++; byId("map-problem").hidden = true; });
    watched.on("tileerror", () => { failed++; });
    watched.on("load", () => {
      if (watched !== tiles || loaded || !failed) return;
      byId("map-problem").textContent = `The ${name} map has nothing here, or could not load. Try another map.`;
      byId("map-problem").hidden = false;
    });
  }

  // Adds to the credit when the FAA last replaced its charts, in red if a newer edition should be there by now.
  // The date is the server's, of the first picture that loads. The text that the FAA writes about each map also
  // has a date, but it does not always change with the charts. Without an answer, there is just no date.
  function showEdition(dated, { url }) {
    if (!url.includes(FAA_TILES)) return;
    dated.once("tileload", async ({ tile }) => {
      try {
        const from = Date.parse((await fetch(tile.src, { method: "HEAD" })).headers.get("Last-Modified"));
        if (dated !== tiles || Number.isNaN(from)) return;
        const old = (zuluTime() ?? Date.now()) - from > EDITION_DAYS * 86400000;
        const text = make("span", old ? "old" : "", `updated ${new Date(from).toISOString().slice(0, 10)}`).outerHTML;
        map.attributionControl.addAttribution(text);
        dated.on("remove", () => map.attributionControl.removeAttribution(text));
      } catch { /* no date */ }
    });
  }

  // The buttons that choose the map.
  for (const { code, name } of layers) {
    const label = make("label");
    const input = make("input");
    Object.assign(input, { type: "radio", name: "layer", value: code });
    input.onchange = () => { store.set(LAYER_KEY, code); showLayer(findLayer(code)); };
    label.append(input, make("span", "", name));
    byId("layers").append(label);
  }

  // ---- One VOR, fix or airport ----
  // 39.9130 becomes N39 54.78, as in flight plans and on charts.
  function degrees(value, positive, negative, digits) {
    const minutes = Math.round(Math.abs(value) * 6000) / 100;
    return `${value < 0 ? negative : positive}${String(Math.floor(minutes / 60)).padStart(digits, "0")} ${(minutes % 60).toFixed(2).padStart(5, "0")}`;
  }
  const placeText = ({ at: [latitude, longitude] }) => `${degrees(latitude, "N", "S", 2)} ${degrees(longitude, "E", "W", 3)}`;
  // Fixes have codes of their own. Some navaids share one, and then the link has the name too: #AA/kenie. A few even
  // share both, such as the NDB and the TACAN at Lakehurst, NJ. Then it also has the type: #NEL/lakehurst/ndb.
  // An airport has the word airport: #DEN/airport. Most share their code with a VOR nearby.
  const sameCode = (point) => [...navaids, ...fixes].filter(({ id }) => id === point.id);
  function linkOf(point) {
    if (point.type === "Airport") return `#${point.id}/airport`;
    const others = sameCode(point).filter((other) => other !== point);
    if (!point.name || !others.length) return `#${point.id}`;
    const isShared = others.some(({ name }) => linkText(name) === linkText(point.name));
    return `#${point.id}/${linkText(point.name)}${isShared ? `/${linkText(point.type)}` : ""}`;
  }

  // Shows a point on the map, and what is known about it in the row above.
  function show(point) {
    shown = point;
    marks.clearLayers();
    for (const [color, weight] of [["#fff", 7], ["#d4006a", 3]]) {
      L.circleMarker(point.at, { radius: 13, color, weight, fill: false, interactive: false }).addTo(marks);
    }
    L.tooltip({ permanent: true, direction: "right", offset: [16, 0], className: "point-label" })
      .setLatLng(point.at).setContent(make("b", "", point.id)).addTo(marks);
    map.setView(point.at, map.getZoom(), { animate: false }); // the zoom stays as the visitor left it

    const facts = [point.type, point.icao, point.signal, point.place, point.center, placeText(point)].filter(Boolean).join(" · ");
    byId("found").replaceChildren(make("b", "", point.id), make("span", "", [point.name, facts].filter(Boolean).join(" · ")));
    if (point.shut) byId("found").append(make("span", "shut", "Shut down"));
    // The others with this code, to switch to.
    const others = [...sameCode(point), ...airports.filter(({ id }) => id === point.id)].filter((other) => other !== point);
    if (others.length) byId("found").append(make("span", "also", `Also ${point.id}:`), ...others.map((other) => {
      const button = make("button", "text-button", [other.name, other.type, other.place].filter(Boolean).join(", "));
      button.onclick = () => open(other);
      return button;
    }));
    document.title = `${point.id} · ${pageTitle}`;
  }
  const pageTitle = document.title;

  // Shows a point and puts it in the address, so that Back works and the address can be shared.
  // "keepMap" goes with the address, also for Back and Reload: an airport found here stays on the map that is chosen,
  // while one that the chart pages ask for opens on the enroute chart.
  function open(point) {
    history[location.hash === linkOf(point) ? "replaceState" : "pushState"]({ keepMap: true }, "", linkOf(point));
    show(point);
  }

  // Airports open from the chart pages on an enroute chart: IFR low, or IFR high if that was the last one chosen. Another map chosen
  // earlier stays saved for the next visit.
  function useEnrouteChart() {
    if (ENROUTE_LAYERS.includes(layer.code)) return;
    const next = findLayer(DEFAULT_LAYER);
    if (tiles) { showLayer(next); return; }
    layer = next; // the page is starting, and shows this layer itself
    map.setZoom(next.zoom, { animate: false });
  }

  // ---- The fixes ----
  let fixesState = "waiting"; // then "here", or "failed" if the file could not be loaded
  let openWhenFound = false; // Enter was pressed for something that may be a fix, before they were here
  // Loads the fixes, once. After that, the search and the address are looked at again, if they had found nothing yet.
  async function loadFixes() {
    try {
      await loadScript("data/fixes.js");
      if (fixesState === "here") return;
      fixes = (window.FIXES ?? []).map(([id, latitude, longitude, center]) =>
        ({ id, type: "Fix", name: "", at: [latitude, longitude], center }));
      fixesState = "here";
    } catch { fixesState = "failed"; }
    if (!shown && location.hash) openAddress();
    if (!results.hidden && input.value) {
      const enter = openWhenFound;
      const chosen = results.querySelector(".selected")?.getAttribute("href");
      input.oninput();
      const again = [...results.querySelectorAll("a")].find((link) => link.getAttribute("href") === chosen);
      if (again) select(again); // the highlight stays where it was
      else if (enter) results.querySelector("a")?.click();
    }
  }

  // Shows what the address asks for: map.html#BJC, or map.html#DEN/airport.
  // KDEN works for DEN, and an airport without a VOR of its code needs only that: map.html#APA. True if it asks for something.
  function openAddress() {
    let wanted;
    try { wanted = decodeURIComponent(location.hash.slice(1)); } catch { return false; }
    const [code, name, type] = wanted.split("/");
    if (!code) return false;
    const hasCode = ({ id, icao }) => [id, icao].includes(code.toUpperCase());
    const isAirport = name === "airport";
    const points = isAirport ? [] : [...navaids, ...fixes].filter(hasCode);
    const found = points.length ? points : airports.filter(hasCode);
    const named = found.filter((one) => name && linkText(one.name) === name);
    const point = named.find((one) => linkText(one.type) === type) ?? named[0] ?? found[0];
    if (!point) {
      shown = undefined;
      marks.clearLayers();
      document.title = pageTitle;
      byId("found").replaceChildren(make("span", "", isAirport || fixesState === "here" ? `There is no ${isAirport ? "airport" : "VOR, fix or airport"} ${code.slice(0, 20)} in this cycle.`
        : fixesState === "failed" ? FIXES_FAILED : `Looking for ${code.slice(0, 20)}…`));
      return false;
    }
    show(point);
    if (point.type === "Airport" && !history.state?.keepMap) useEnrouteChart();
    return true;
  }

  // ---- Search ----
  const input = byId("search");
  const results = byId("results");
  results.setAttribute("role", "listbox");
  results.setAttribute("aria-label", "Search results");
  for (const [name, value] of Object.entries({ role: "combobox", "aria-controls": "results", "aria-autocomplete": "list", "aria-expanded": "false" })) {
    input.setAttribute(name, value);
  }

  // The names of the airports as they are compared, worked out once here and not at every key press.
  const airportWords = airports.map(({ name, place }) => [name, place].map((text) => shortenWords(plainText(text))));

  // The points that match, best first: whole codes, starts of the codes of navaids and airports, of their names, of
  // fixes, and then names with the words anywhere in them. An airport is also found by its city. Of equal matches,
  // navaids come before airports.
  function find(query) {
    const ranked = [[], [], [], [], []];
    for (const one of navaids) {
      const name = plainText(one.name);
      const rank = one.id === query ? 0 : one.id.startsWith(query) ? 1 : name.startsWith(query) ? 2 : name.includes(query) ? 4 : -1;
      if (rank >= 0) ranked[rank].push(one);
    }
    const words = shortenWords(query);
    airports.forEach((one, index) => {
      const codes = [one.id, one.icao], names = airportWords[index];
      const rank = codes.includes(query) ? 0 : codes.some((code) => code.startsWith(query)) ? 1
        : names.some((name) => name.startsWith(words)) ? 2 : names.some((name) => name.includes(words)) ? 4 : -1;
      if (rank >= 0) ranked[rank].push(one);
    });
    for (const one of fixes) {
      if (one.id.startsWith(query)) ranked[one.id === query ? 0 : 3].push(one);
    }
    return ranked.flat().slice(0, MAX_RESULTS);
  }

  function hide() {
    results.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }
  // Moves the highlight to a result.
  function select(link) {
    for (const other of results.querySelectorAll("a")) {
      other.classList.toggle("selected", other === link);
      other.setAttribute("aria-selected", String(other === link));
    }
    input.setAttribute("aria-activedescendant", link.id);
    link.scrollIntoView({ block: "nearest" });
  }

  input.oninput = () => {
    openWhenFound = false; // typing on takes back an Enter that is still waiting
    const query = plainText(input.value);
    if (!query) { hide(); return; }
    if (fixesState === "waiting") loadFixes(); // without waiting for the pictures any longer
    const links = find(query).map((point, index) => {
      const link = make("a");
      link.href = linkOf(point);
      link.id = `result-${index}`;
      link.setAttribute("role", "option");
      link.append(make("b", "", point.id), ` ${point.name} `, make("small", "", [point.type, point.icao, point.signal, point.place, point.center].filter(Boolean).join(" · ")));
      link.onclick = (event) => {
        event.preventDefault();
        input.value = "";
        hide();
        open(point);
      };
      return link;
    });
    results.replaceChildren(...links);
    results.hidden = false;
    input.setAttribute("aria-expanded", "true");
    if (links.length) select(links[0]);
    else {
      // A site for one center has only the airports of that center, but every VOR and fix.
      const [only, ...more] = Object.keys(SITE.centers);
      const nothing = fixesState === "waiting" ? "Loading the list of fixes…" : fixesState === "failed" ? FIXES_FAILED : navaids.length || fixes.length || airports.length ? `No VOR, fix or airport matches.${more.length ? "" : ` This site has only the airports in ${only}.`}`
        : "The list of VORs, fixes and airports is missing from this update of the site.";
      results.append(make("p", "", nothing));
      input.removeAttribute("aria-activedescendant");
      announce(nothing);
    }
  };
  input.onfocus = input.oninput;
  // Arrow keys move the highlight, Enter opens the highlighted result, and Escape clears the search.
  input.onkeydown = (event) => {
    const links = results.hidden ? [] : [...results.querySelectorAll("a")];
    const at = links.findIndex((link) => link.classList.contains("selected"));
    if (event.key === "Escape") { input.value = ""; hide(); }
    else if (event.key === "Enter") {
      event.preventDefault();
      if (links.length) links[at]?.click(); else openWhenFound = fixesState === "waiting";
    }
    else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && links.length) {
      event.preventDefault();
      select(links[(at + (event.key === "ArrowDown" ? 1 : links.length - 1)) % links.length]);
    }
  };
  byId("search-clear").onclick = () => { input.value = ""; hide(); input.focus(); };
  document.addEventListener("click", (event) => { if (!event.target.closest(".search")) hide(); });

  // ---- Page start ----
  // The middle of the navaids of the center that was open last, so that the map starts near home.
  function home() {
    const saved = store.get(`${STORAGE_PREFIX}center`);
    const center = Object.hasOwn(SITE.centers, saved ?? "") ? saved : Object.hasOwn(SITE.centers, DEFAULT_CENTER) ? DEFAULT_CENTER : Object.keys(SITE.centers)[0];
    const places = navaids.filter((one) => one.center === center).map(({ at }) => at);
    const middle = (part) => places.map((at) => at[part]).sort((a, b) => a - b)[places.length >> 1];
    return places.length ? [middle(0), middle(1)] : DENVER;
  }
  map.setView(home(), layer.zoom);
  // Before the pictures, so that none are loaded for a place that is left at once. For the same reason, an address that
  // is not a VOR or an airport, and so may be a fix, waits for the fixes.
  const start = () => {
    showLayer(layer);
    tiles.once("load", loadFixes);
    setTimeout(loadFixes, FIXES_WAIT_MS);
  };
  if (openAddress() || location.hash.length < 2) start(); else loadFixes().then(start);
  window.addEventListener("hashchange", openAddress);
  // The address does not change when an airport's page asks for the same airport again, after the map was moved or
  // another map chosen. So that page also says what it asked for. See "Enroute map" in app.js.
  // Firefox refuses the channel where the visitor has blocked cookies.
  try {
    new BroadcastChannel(`${STORAGE_PREFIX}map`).onmessage = ({ data }) => { if (data === location.hash) { history.replaceState(null, ""); openAddress(); } };
  } catch {}
  if (!shown) input.focus();
})();
