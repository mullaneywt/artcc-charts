# ARTCC Charts

FAA terminal charts for all 21 ARTCCs, built for VATSIM controllers. Open, pin and switch
between procedures during a controlling session.

**Open the site: <https://artcc-charts.com/>**

There is also a site for ZDV only: <https://artcc-charts.com/zdv/>

For flight simulation only. This is not an FAA product. Do not use the charts for real-world
flying or air traffic control.

<a href="artcc_charts/static/flyer.webp"><img src="artcc_charts/static/flyer.webp" width="420" alt="Flyer that shows what the site can do"></a>
<a href="artcc_charts/static/flyer-2.webp"><img src="artcc_charts/static/flyer-2.webp" width="420" alt="Page 2 of the flyer: setting up a session, and the tools"></a>

## What it does

- **Pins.** Pin a chart for 12 hours, or until you remove it. Pinned charts stay in a row at the
  top, whichever airport or ARTCC you are looking at.
- **Recent charts.** The last eight charts you opened are one click away. The × at the right end of the row clears them, and **Undo** brings them back for the next 10 seconds.
- **Search.** Find any airport by its code, name or city, or a departure or arrival by its short
  code, such as BAYLR6 or DEN3. Results in the ARTCC you have open come first. Escape or the
  **×** clears the box.
- **Filters.** Show one chart type, such as approaches or departures. At busy airports, switch
  kinds of approach on and off: ILS, RNAV (RNP), RNAV (GPS) and others.
- **Runways.** At airports with approaches to more than one runway, click the wheel beside
  Approaches to hide the runways that are not in use. FIELD stands for approaches without a
  runway, such as VOR-A. The site remembers your choice at each airport for 12 hours, and **Show
  all runways** brings them back sooner.
- **Sessions.** Click **Set up session**, pick the positions you work, such as D01 or ZDV, and set the
  active runways of all their airports in one place. Clicking an arrow picks every runway in that
  direction. The runways that best match the wind in VATSIM's METAR are picked for you, with any others
  that point within 20 degrees of them and the wind shown, and you can change them before you start.
  With calm, light (under 5 knots) or variable wind, or without a recent METAR, every runway stays on. So they do if the wind favors a runway without an approach. The row of airports then shows the active runways behind each code, and no
  runways where every one is on. A session lasts 12 hours. To change or end it, click the same button, which now has its name. Typing a position such as D01 in the search opens it too.
  The sectors of D01 (Denver, Grand Junction and Pueblo) are separate positions, so pick one or more.
  Elsewhere, the airports of each approach control come from the FAA, so they may differ from VATSIM's.
- **Inbound and departing aircraft.** Pick **Arrival** or **Both** in Preferences or in **Set up session**, with a session that
  includes the center, such as ZDV, or one or more approach facilities, such as D01. The row of airports then shows in
  brackets how many VATSIM aircraft are flying to each one. `DEN 16R 17L (2)` has two active runways and 2 inbound. **Both**
  also shows how many are on the ground there before they depart: `DEN 16R 17L (↓2 ↑3)` has 2 inbound and 3 departing.
  Airports without any are dimmer, and ECHO airports join the row while they have some.
  - When you open one of these airports, the arrivals that its inbound aircraft filed are highlighted in the chart list,
    with their number, such as ↓2. With **Both**, so are the departures that its departing aircraft filed, such as ↑1.
    A departure stays highlighted after takeoff, until the aircraft is 80 miles from the airport.
    This is what the pilots planned, which may differ from what they are cleared for. An aircraft that filed no
    procedure highlights none, and one that filed an older or newer revision highlights the current chart.
  - Without the center in the session, only the airports of your positions count, and the others are dimmer too. A tower
    alone is not enough.
  - An inbound aircraft is flying inside the center, with that airport as the destination in its flight plan. A departing
    one is on the ground within 5 miles of the airport that its flight plan starts from. Aircraft without a flight plan,
    or on the ground after landing, do not count.
  - It is checked every 2½ minutes, counted from the full hour, and when you open or reload the page. The end of the row says
    when, and a click there checks again. After a check finds that the last aircraft landed, took off or left, the airport
    shows (0) for 5 more minutes.
  - The **−** button in the row hides the dimmer airports and the **ECHO** button, also airports with active runways, and
    then becomes a button such as **+17** that brings them back. It is the same setting as **Hide airports without
    traffic** in Preferences and **Set up session**, and it is kept. The airport you have open stays in the row, and so do
    the last 8 others you opened, for 10 minutes after you left each one. Search finds them all.
- **Directions.** The small letters on an arrival's button, such as NE, are the side of the airport it
  comes from. On a departure's, they are the side it goes to. They are worked out from the FAA's routes, about
  40 miles from the airport. A procedure without a clear direction has none, such as a radar vector
  departure. You can hide them in Preferences.
- **Short codes.** An arrival or departure shows its short code below its name if you could not guess it,
  such as (JNC1) for GRAND JUNCTION ONE. Where the FAA has no code, the site forms one from the name or
  the airport, such as (DEN3) for DENVER THREE. A few procedures have none.
- **Find a chart.** At airports with many charts, type part of a name or a short code, such as 16R, ILS 16 or DEN3,
  in the **Find chart** box. It looks through every chart there, hidden ones too. The **/** key takes you to it,
  Enter opens the first chart, and Escape or the **×** clears it.
- **Weather.** Click the windsock beside the airport name for its METAR and TAF, from the
  [Aviation Weather Center](https://aviationweather.gov/). Charts stay clickable while it is open.
- **Enroute chart.** Click the map icon beside the windsock, or press **M**, to see where the airport is on the IFR
  low enroute chart, in a tab of its own. If you chose IFR high last time, it opens that one.
- **Wind and altimeter.** They are at the right edge of the windsock's line, with the time of the report, from VATSIM's METARs.
  The small arrow points where the wind blows, with north up. It is left out when the wind is calm or variable, or the report is old.
  The site asks again every ten minutes. A report over 90 minutes old is marked as old.
- **Full screen on a tablet.** Tap the button with four corners beside the wrench to hide the browser's bars. Tap it
  again to bring them back. Opening another center ends full screen.
- **Rotate a chart on a tablet.** Tap **Rotate** above an open chart to turn it to the right, such as a chart printed
  sideways. It opens that way from then on, also from pins and after FAA updates. On a computer, use the button of
  the browser's own chart viewer.
- **Tools.** Click the wrench beside **Set up session**. **Aircraft lookup** finds an aircraft by type code
  or name, and shows a photo, its engines, CWT category, approach category, size and more. **Wake separation (CWT)**
  shows the wake minimums between two aircraft, in miles and minutes, following and on approach, with the
  whole tables below. It takes type codes, names or the CWT categories A to I. Charts stay clickable
  while a tool is open.
- **Pages.** Jump straight to a page of a chart that has several.
- **Every ARTCC.** Switch between all 21 in one menu, or list only the ones you work.
- **Your way.** FAA or ICAO codes, three color schemes and three text sizes.
- **Backup.** **Make a backup** in Preferences turns your pins, recent charts and preferences into text. Paste
  it into Preferences in another browser or computer to have them there too. It replaces what is there.
- **Dark charts.** Turn the white charts dark with the **Dark chart** button above an open chart.
  It stays on for every chart until you switch it off. Printing is not affected.
- **Zulu clock.** The upper right corner shows the time in Zulu, such as 0010/30 for 0010Z and 30
  seconds. It is set from the web server, so it is right even if your computer's clock or time zone is
  not. If the server cannot be reached, it shows your computer's time, marked **device clock**.
- **Current.** The site updates itself for each 28-day FAA cycle. The bottom of every page
  shows the cycle's dates, and a warning appears if the charts have expired. Its **×**
  hides it for 12 hours.

## How to use it

1. Pick your ARTCC. The site opens it again on your next visit.
2. Pick an airport from the row at the top. Class B airports are red, Class C blue and Class D
   green. All the others are behind the **ECHO** button.
3. Click a chart. It opens beside the list. On a phone it opens in a new tab.
4. Click the pin in the corner of a chart to keep it for 12 hours. Click again to keep it until
   you remove it, and once more to remove it.

A few more things:

- Add an airport to the address to go straight to it, such as
  <https://artcc-charts.com/ZDV.html#DEN>. `#KDEN` works too.
- When a chart is open, the address in your browser is a link to that chart, which you can
  copy and share.
- The [VOR and fix map](https://artcc-charts.com/map.html) finds a VOR by its name or code, a fix by
  its code, or an airport by its code, name or city, and shows it on a world map, satellite pictures, the VFR sectional, or the IFR low or high enroute
  chart. Add one to the address to open with it, such as `map.html#BAYLR`, or
  `map.html#DEN/airport` for an airport. The wrench's menu
  has it too.
- **Preferences**, at the bottom of every page, has the colors, the text size, the airport
  codes, the charts to show first and the ARTCC menu.

## The charts

The charts are the FAA's own, opened from the
[FAA website](https://www.faa.gov/air_traffic/flight_info/aeronav/digital_products/dtpp/).
New cycles take effect at 0901Z every 28 days, and the site picks them up soon after.

## Where the data comes from

| What you see | Source |
| --- | --- |
| Charts, and the names and codes of airports | The FAA's [terminal charts](https://www.faa.gov/air_traffic/flight_info/aeronav/digital_products/dtpp/) and their index |
| Each airport's ARTCC, airspace class, approach control and runway directions, and the directions of arrivals and departures | The FAA's [airport data (NASR)](https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/), with a few changes made by hand, such as the sectors of D01 that VATSIM uses |
| Wind and altimeter beside the airport name, and the wind in **Set up session** | [VATSIM](https://vatsim.net/)'s METAR service |
| Inbound and departing aircraft | [VATSIM](https://vatsim.net/)'s data feed, and the boundaries of the ARTCCs and places of the airports from the FAA's airport data (NASR) |
| VORs, fixes and airports on the map | The same FAA airport data |
| The maps | The FAA's sectional and enroute charts, [OpenStreetMap](https://www.openstreetmap.org/copyright) (World) and the US Geological Survey's [National Map](https://www.usgs.gov/programs/national-geospatial-program/national-map) (Satellite) |
| METAR and TAF behind the windsock | The National Weather Service's [Aviation Weather Center](https://aviationweather.gov/) |
| Aircraft in the tools | The FAA's [Aircraft Type Designators](https://www.faa.gov/regulations_policies/orders_notices/index.cfm/go/document.current/documentNumber/7360.1) (JO 7360.1K), and its [Aircraft Characteristics Database](https://www.faa.gov/airports/engineering/aircraft_char_database) (October 2024) for approach categories, sizes and weights |
| Photos of aircraft | [Wikimedia Commons](https://commons.wikimedia.org/). Each names its photographer and license |
| Wake separation (CWT) | The FAA's [Air Traffic Control order](https://www.faa.gov/air_traffic/publications/atpubs/atc_html/) (JO 7110.65CC) |
| Zulu clock | The web server the site is on |

## Your pins and settings

Pins, recent charts and preferences are saved only in your own browser. They are not sent
anywhere, and there are no accounts. Another browser or device starts fresh, unless you restore a backup, and the full site
and the ZDV site each keep their own. To clear them, use **Clear recents**, **Clear pins** or
**Clear all stored data** in Preferences.

## Problems and ideas

If the site shows a warning, [WARNINGS.md](WARNINGS.md) says what it means and what to do.

[Report a problem or suggest something on GitHub](https://github.com/mullaneywt/artcc-charts/issues).

## For builders and maintainers

- [BUILDING.md](BUILDING.md): build the site yourself, save an offline copy with the chart
  PDFs, make a site for one ARTCC, or publish your own copy.
- [MAINTAINING.md](MAINTAINING.md): how the code is laid out, how to change it, and how
  changes are released.

## Credits

Inspired by the [Oakland ARTCC charts site](https://charts.oakartcc.org/), which is built with
the [charts site generator](https://github.com/vzoa/charts-site-generator) created by Ken Greim.
ARTCC Charts is a separate project. It is not affiliated with or endorsed by its author or
Oakland ARTCC.

## License

The code of ARTCC Charts is free to use, change and share under the [MIT License](LICENSE).
The license does not cover what comes from others, which keeps its own terms:

- **Leaflet**, which draws the map, has its own
  [BSD 2-Clause License](artcc_charts/static/leaflet-license.txt).
- **Charts, maps, weather, traffic and other data** from the sources listed above, also where
  they show in the pictures here.
- **Photos of aircraft.** Each has the license named with it, also the one in the flyer.
