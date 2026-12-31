# Warnings and messages

What the site can tell you, what it means and what to do. The examples use ZDV, and the weather reports in
the pictures are made up. Back to the [README](README.md).

## Red warnings

### Charts have expired

<img src="docs/warnings/expired-charts.png" width="720" alt="A red bar under the airports says that the charts have expired">

> These charts expired on 2027-01-21. Do not rely on them until the site updates.

The FAA cycle has ended, and the site does not have the new one yet. The dates at the bottom right are red too, on every page. The **×** hides the bar for 12 hours in every ARTCC, but the dates stay red:

<img src="docs/warnings/expired-charts-closed.png" width="360" alt="The cycle dates in red at the bottom of the page">

**What to do:** Reload the page. If the bar stays, the site has not updated yet. If the clock also says **device clock**, check the date on your device.

### Device clock

<img src="docs/warnings/device-clock.png" width="360" alt="The words device clock in red beside the Zulu clock">

> device clock

The site could not get the time from its web server, so the Zulu clock shows your device's own time, which may be wrong.

**What to do:** Check your connection and the clock of your device. The site tries again every 30 seconds.

### Old weather report

<img src="docs/warnings/old-metar.png" width="360" alt="The time of the weather report in red, with the word old">

> 0953Z old

VATSIM's latest report for this airport is more than 90 minutes old. After a day it shows the age instead, such as **3d old**. The arrow for the wind is left out. Point at the report to see the whole METAR. A part that the report does not have shows as **wind n/a** or **alt n/a**.

**What to do:** Click the windsock for the METAR and TAF from the Aviation Weather Center.

### Pins not saved

<img src="docs/warnings/pins-not-saved.png" width="720" alt="A red bar says that pins could not be saved">

> Your pins could not be saved, because this browser's storage is full or switched off. Changes to them are lost when you leave this page.

The browser refused to save a pin.

**What to do:** Let the site store data in the settings of your browser, or free some space.

### Preferences not saved

<img src="docs/warnings/preferences-not-saved.png" width="720" alt="A red line at the top of the Preferences page">

> This browser is blocking storage for this site, so preferences cannot be saved.

The browser does not let the site save anything, or its storage is full.

**What to do:** The same as for pins.

## A chart does not show

### Your browser cannot show charts

<img src="docs/warnings/browser-cannot-show-charts.png" width="720" alt="A message in place of the chart">

> This browser cannot show charts on this page. Press “Open at FAA” above to see this one, or use a browser that can show them, such as Firefox.

The browser cannot show a PDF inside a page. Chrome on Android tablets is one of these.

**What to do:** Use **Open at FAA**, or open the site in Firefox.

In an offline copy, the message has a link, **Open the saved chart**, which works without the internet.

### The chart is not in this cycle

<img src="docs/warnings/chart-withdrawn-link.png" width="720" alt="A message that the chart is not in this cycle">

> That chart is not in FAA cycle 2613. It may have been withdrawn or renamed.

You opened a link to a chart that the FAA no longer lists. For a pinned chart, the pin is crossed out, and a click on it names the chart:

<img src="docs/warnings/chart-withdrawn-pin.png" width="720" alt="A crossed-out pin, and a message that names the chart">

**What to do:** Look for its new name in the airport's list. Remove the pin with its **×**.

### A pinned chart did not load

<img src="docs/warnings/pin-could-not-load.png" width="720" alt="A crossed-out pin, and a message to reload the page">

> Could not load this chart. Reload the page to try again.

The pin is for a chart of another ARTCC, whose list of charts did not load. The pin is crossed out, but it is not lost.

**What to do:** Check your connection and reload the page.

## Nothing is found

### The airport is not in this ARTCC

<img src="docs/warnings/airport-not-in-center.png" width="360" alt="A message in place of the charts">

> ORD is not in ZDV, or has no charts. Try the search.

A link asked for an airport that the open ARTCC does not have.

**What to do:** Type the airport in the search. On the full site it covers every ARTCC.

### The search finds nothing

<img src="docs/warnings/search-no-match.png" width="720" alt="The search box with a message below it">

> No airport or procedure code matches. Hawaii, Guam, American Samoa, Puerto Rico and the Virgin Islands are not on this site.

Nothing has that code, name or city. The ZDV site covers only ZDV, and says so:

<img src="docs/warnings/search-no-match-zdv-site.png" width="720" alt="The same message on the ZDV site">

**What to do:** Check the spelling. On the ZDV site, use the [full site](https://artcc-charts.com/) for other airports.

### The search did not load

<img src="docs/warnings/search-could-not-load.png" width="720" alt="The search box with a message to reload the page">

> Search could not load. Reload the page to try again.

The list of airports did not arrive.

**What to do:** Check your connection and reload the page.

### A tool did not load

<img src="docs/warnings/tool-could-not-load.png" width="720" alt="The window of a tool with a message to reload the page">

> This tool could not load. Reload the page to try again.

The files of the tool did not arrive.

**What to do:** Check your connection and reload the page.

### Find chart finds nothing

<img src="docs/warnings/find-chart-no-match.png" width="360" alt="The Find chart box with a message below it">

> No chart found at this airport.

No chart of the open airport has those words in its name.

**What to do:** Press the **×** in the box to see all charts again.

### The map finds or shows nothing

> No VOR, fix or airport matches.

> There is no VOR, fix or airport ABCDE in this cycle.

> There is no airport ABC in this cycle.

The site has no navaid, fix or airport with that code or name. Test signals (VOT) are left out, because some have the code of a real VOR. The map has the same airports as the rest of the site, so the site for one ARTCC finds only the airports there, and says so.

> The IFR low map has nothing here, or could not load. Try another map.

The FAA's charts cover only the United States and a little around it, and the satellite pictures are for the United States too. The owner of the map may also be out of reach for a moment.

> updated 2026-12-23

In the corner of the map, this is the day the FAA last replaced its charts there. It turns red when a newer edition should have come.

**What to do:** Check the spelling, or choose another map above it.

## Some charts are hidden

### Runways or kinds of approach are off

<img src="docs/warnings/runways-hidden.png" width="360" alt="Two lines above the approaches say what is hidden">

> Active: 25, 26. Show all runways
>
> 25 has only ILS and GPS approaches. Show them

The first line shows while some runways are switched off. The second shows when an active runway has approaches, but only of kinds that are switched off.

**What to do:** Click **Show all runways** or **Show them**.

## Set up session

### The wind picked the runways

<img src="docs/warnings/session-wind.png" width="660" alt="The session window, with runways picked by the wind">

> VATSIM's wind picked the runways at 3 airports. Check them, because the others are hidden once you start.

The runways closest to the wind start out picked, with any others that point within 20 degrees of them. Where the wind picks none, every runway stays on, and the line under the airport says why:

| Words | Meaning |
| --- | --- |
| `00000KT, calm`, `17003KT, light` | The wind is under 5 knots |
| `VRB06KT, variable` | The wind has no direction |
| `17012KT, tailwind on all` | Every runway with an approach would have a tailwind |
| `22012KT, favors 22, which has no approach` | The best runway for this wind has no approach chart |
| `17012KT, runway directions unknown` | The FAA's data does not have the direction of every runway |
| `Old METAR` | The report is more than 90 minutes old |
| `No METAR`, `No wind in METAR` | VATSIM has no report, or one without wind |
| `VATSIM did not answer` | The report did not arrive |

**What to do:** Check the picks against the runways that are really in use, and change them before you start.

### The tower is not in this ARTCC

<img src="docs/warnings/session-tower-unknown.png" width="660" alt="The session window with a message beside the tower box">

> That airport is not in ZDV, or has no charts.

You added the tower of an airport that the open ARTCC does not have.

**What to do:** Check the code, or open the ARTCC that has it first.

## Inbound and departing aircraft

### Aircraft need more than a tower

<img src="docs/warnings/inbound-tower-only.png" width="660" alt="The session window with a message under Inbound and departing aircraft">

> Pick ZDV or an approach facility above too. Aircraft do not show for a tower alone.

Inbound and departing aircraft is set to **Arrival** or **Both** in **Set up session**, but only towers are picked.

**What to do:** Pick the center or an approach facility as well, or leave it. The session works without them.

### VATSIM did not answer

<img src="docs/warnings/inbound-no-answer.png" width="720" alt="The row of airports with a message at its right end">

> VATSIM did not answer. From 0553Z

The list of aircraft did not arrive, so the numbers and the highlighted arrivals and departures are from the time shown. After 15 minutes without an answer they are taken away, and no airport is dimmed. If it says **Aircraft not available. The FAA's center boundaries are missing**, the site was built without them, and it comes back with a later update.

**What to do:** Nothing, because the site tries again every 2½ minutes. To try sooner, click the message.

## Questions before something is deleted

The buttons under **Stored data** in Preferences ask first. What they delete cannot be brought back. **Cancel** changes nothing.

### Clear recents

<img src="docs/warnings/clear-data-question-recents.png" width="720" alt="The question after Clear recents">

> Clear all recent charts and airports, in every ARTCC? Pins stay. This cannot be undone.

Deletes the charts and airports you opened last.

### Clear pins

<img src="docs/warnings/clear-data-question-pins.png" width="720" alt="The question after Clear pins">

> Clear all pinned charts and airports, short-term and long-term, in every ARTCC? This cannot be undone.

Deletes every pin.

### Clear all stored data

<img src="docs/warnings/clear-data-question-all.png" width="720" alt="The question after Clear all stored data">

> Clear all of it, preferences too? The flyer will show again. This cannot be undone.

Deletes everything this site saved in your browser.

### Restore a backup

<img src="docs/warnings/restore-question.png" width="720" alt="The question after Restore from this text">

> Replace everything saved here with the backup of Dec 29, 2026? It has 2 pins, 3 recent charts and airports and 6 other settings. This cannot be undone.

The backup takes the place of your pins, recent charts and preferences. If it also says that some items are not for this site, they are left out, such as pins of other ARTCCs on the ZDV site.

**What to do:** To keep what you have now, choose **Cancel** and make a backup of it first.

## Other messages

### The backup is refused

<img src="docs/warnings/backup-refused.png" width="720" alt="A red line under the box for the backup in Preferences">

> This backup was changed or is damaged under "colors", so all of it was refused. Nothing was changed.

or

> This is not a complete backup from this site. Copy all of its text, from the first { to the last }. Nothing was changed.

The site checks every part of a backup before it saves anything. One wrong part refuses all of it.

**What to do:** Copy the text again, all of it. If it was changed on the way, for example by a program that replaces quotation marks, make a new backup and send it another way.

### The backup does not fit

> This browser has no room for the backup. Nothing was changed.

The storage that the browser gives this site is full.

**What to do:** Use **Clear all stored data** in Preferences, and restore the backup again.

### JavaScript is off

<img src="docs/warnings/javascript-off.png" width="720" alt="A line at the bottom of the page says that the site needs JavaScript">

> This site needs JavaScript.

The browser does not run scripts, so nothing on the page works. The Preferences page says **This page needs JavaScript.**

**What to do:** Switch JavaScript on for this site.

### Dev copy

<img src="docs/warnings/dev-copy.png" width="720" alt="The words DEV COPY in red at the bottom of the page">

> DEV COPY, for trying changes

You are on the copy where changes are tried first. Things may not work there, and it keeps its own pins and settings.

**What to do:** Use the [live site](https://artcc-charts.com/) for a session.
