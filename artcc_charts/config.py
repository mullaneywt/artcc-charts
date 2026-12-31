"""Settings that rarely change: the centers, chart types and FAA addresses.

Edit the values here, run the tests (python -m unittest), then build with --force to see
the result. Without --force, a build stops early because the cycle is already built.
"""

# The name shown on every page.
# A site for one center is named after it instead, such as "ZDV Charts". See render.py.
SITE_NAME = "ARTCC Charts"

# Where the full site is, for links to it from the single-center sites.
# If the repository moves too, also change the GitHub link in templates/about.html.
SITE_URL = "https://artcc-charts.com/"
# Until the end of 2026 the site was at mullaneywt.github.io/artcc-charts/, and browsers keep saved data for each
# address apart. A small page at the old one, old-address/index.html, can hand over what was saved there. That is
# switched off with "" here, because the page is not published. To switch it on, publish it and put its address here:
# https://mullaneywt.github.io/artcc-charts-move/. See "The move to artcc-charts.com" in MAINTAINING.md.
MOVER_URL = ""

# Centers that also get a site of their own, in a folder of the full one, such as zdv/.
# For example, ["ZDV", "ZLC"] would add zlc/. Each code must be in CENTERS below.
SINGLE_CENTER_SITES = ["ZDV"]

# The 21 ARTCCs: the FAA's code, and the name shown beside it. The pages sort them for
# display, by code or by name, so the order here does not matter to visitors.
# Codes are part of page addresses (ZDV.html) and of visitors' saved pins, so do not rename one.
CENTERS = {
    "ZAB": "Albuquerque",
    "ZAN": "Anchorage",
    "ZAU": "Chicago",
    "ZBW": "Boston",
    "ZDC": "Washington",
    "ZDV": "Denver",
    "ZFW": "Fort Worth",
    "ZHU": "Houston",
    "ZID": "Indianapolis",
    "ZJX": "Jacksonville",
    "ZKC": "Kansas City",
    "ZLA": "Los Angeles",
    "ZLC": "Salt Lake City",
    "ZMA": "Miami",
    "ZME": "Memphis",
    "ZMP": "Minneapolis",
    "ZNY": "New York",
    "ZOA": "Oakland",
    "ZOB": "Cleveland",
    "ZSE": "Seattle",
    "ZTL": "Atlanta",
}

# Used wherever one center is needed and none is chosen.
# At present that is only --offline without --centers.
DEFAULT_CENTER = "ZDV"

# Facilities the FAA lists apart from the ARTCCs. Their airports are left out.
# To include one, move it into CENTERS. It then also has to pass MIN_CHARTS_PER_CENTER below.
# The first page only reopens a last-used center whose code is Z and two more letters
# (see openCharts in templates/index.html), so HCF would need a change there too.
EXCLUDED_FACILITIES = {
    "HCF": "Honolulu",
    "ZHN": "Honolulu",
    "ZUA": "Guam",
    "ZSU": "San Juan",
    "NZZO": "Auckland Oceanic (Pago Pago)",
}

# Other codes the FAA uses for a few airports, and the center to show them under.
CENTER_FOR_OTHER_FAA_CODE = {
    "ZAP": "ZAN",  # Anchorage Oceanic, run by Anchorage: Adak, Shemya, Atka and others
    "ZAK": "ZOA",  # Oakland Oceanic, run by Oakland: Midway, Wake, Kwajalein and others
    # US airports worked by a Canadian center go under the nearest US one.
    "ZVR": "ZSE",  # Vancouver: Bellingham, Orcas Island
    "ZYZ": "ZMP",  # Toronto: Sault Ste. Marie, Drummond Island
}

# Chart types in display order. Each line has four parts:
#   1. Our own code. It is used in the browser code, the styles, links and saved pins, so do not rename one.
#   2. The heading above the charts.
#   3. The short label on the filter button.
#   4. The FAA's codes for it, from <chart_code> in the FAA index.
# To rename a heading or button, change part 2 or 3. To change the order, move the line.
# A new type also needs a color in static/style.css: search there for "dau" and add a line
# beside each place it appears. FAA codes that are not listed here show under "dau" (Other), and
# the build prints a note about them.
CHART_TYPES = [
    ("iap", "Approaches", "APP", {"IAP"}),
    ("star", "Arrivals", "ARR", {"STAR", "STR"}),  # the FAA renamed STAR to STR
    ("dp", "Departures", "DEP", {"DP", "ODP", "DAU"}),  # DAU: the notes for RNAV departures, "RNAV DP AAUP"
    ("apd", "Diagram", "DIAG", {"APD"}),
    ("lah", "LAHSO", "LAHSO", {"LAH"}),
    ("dau", "Other", "OTH", set()),  # only for codes that are not listed here
    ("min", "Minimums", "MIN", {"MIN"}),
    ("hot", "Hot spots", "HOT", {"HOT"}),
]

# Where the FAA keeps the chart PDFs, the chart index, and the airport and airspace files.
# The parts in braces are filled in when used: {cycle} is a cycle such as 2612, {date} is its
# first day such as 26_Nov_2026, and {group} is APT (airports), CLS_ARSP (airspace
# classes), ATC (approach controls), ARB (boundaries of the centers), NAV (VORs and other navaids) or FIX (fixes).
CHART_BASE = "https://aeronav.faa.gov/d-tpp/{cycle}/"
METAFILE_URL = CHART_BASE + "xml_data/d-tpp_Metafile.xml"
NASR_URL = "https://nfdc.faa.gov/webContent/28DaySub/extra/{date}_{group}_CSV.zip"

# Wikimedia Commons, which has the photos of the aircraft lookup (aircraft-photos.csv). The pages ask the first address
# about a photo (fetchPhoto in static/aircraft.js), and get the picture itself from one of the others.
COMMONS_URL = "https://commons.wikimedia.org/w/api.php"
PHOTO_HOSTS = ["https://upload.wikimedia.org", "https://thumb.wikimedia.org"]

# The FAA's own chart tiles, which the FAA replaces when a new edition of the charts comes out, every 56 days.
FAA_TILES = "https://tiles.arcgis.com/tiles/ssFJjBXIUyZDrSYZ/arcgis/rest/services/"
# The maps to choose from on the VOR and fix map (map.html), in the order of the buttons. Each line has:
#   1. Our own code. Visitors' browsers save it, so do not rename one.
#   2. The name on the button.
#   3. The address of its pictures (tiles). The browser fills in z (zoom), y and x.
#   4. The smallest and the largest zoom to show it at. The largest is the last one that it has pictures for. The
#      smallest of IFR high is not the first, 5, because the FAA's pictures for 5 and 6 leave out the middle of the
#      country. At 6 the map shows those for 7 (see "finer" in static/map.js), which are complete.
#   5. The zoom that the map starts at. One less shows twice as many miles. On a normal window, 8 is about
#      350 miles wide, and 9 about 170. After that, the map stays at the zoom the visitor picked.
#   6. Whose map it is, and a page about it. This must stay visible on the map.
# None needs a key or an account. OpenStreetMap's rules are at https://operations.osmfoundation.org/policies/tiles/.
# render.py lets map.html load pictures from these servers, and check_others.py tries each one daily or weekly.
MAP_LAYERS = [
    ("street", "World", "https://tile.openstreetmap.org/{z}/{x}/{y}.png", 2, 19, 8,
     "© OpenStreetMap contributors", "https://www.openstreetmap.org/copyright"),
    ("satellite", "Satellite", "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}",
     2, 16, 9, "USGS The National Map", "https://www.usgs.gov/programs/national-geospatial-program/national-map"),
    ("vfr", "VFR sectional", FAA_TILES + "VFR_Sectional/MapServer/tile/{z}/{y}/{x}", 8, 12, 9,
     "FAA", "https://www.faa.gov/air_traffic/flight_info/aeronav/digital_products/vfr/"),
    ("low", "IFR low", FAA_TILES + "IFR_AreaLow/MapServer/tile/{z}/{y}/{x}", 7, 12, 9,
     "FAA", "https://www.faa.gov/air_traffic/flight_info/aeronav/digital_products/ifr/"),
    ("high", "IFR high", FAA_TILES + "IFR_High/MapServer/tile/{z}/{y}/{x}", 6, 9, 8,
     "FAA", "https://www.faa.gov/air_traffic/flight_info/aeronav/digital_products/ifr/"),
]

# Checks that must pass before a new build replaces the old one. When one fails, the build says
# which, and the existing site stays up. Look at the FAA's data before loosening a limit.
MIN_CHARTS_PER_CENTER = 100  # fewer than this suggests the FAA's data is incomplete
MAX_UNPLACED_AIRPORTS = 10  # airports with charts that match no center. More suggests a new FAA code
# Shares of the charts that may disappear in one cycle, from a center and from the whole country. From cycle 2612 to
# 2613, the largest losses were 2% (ZDV) and less than 0.1%.
MAX_CENTER_SHRINK = 0.15
MAX_TOTAL_SHRINK = 0.05  # only checked in a build of every center
# The next limits catch FAA files that are complete enough to count, but wrong. Each is for one
# center, and far from the real numbers, which are given for cycle 2613 (December 2026).
MAX_CENTER_GROWTH = 0.25  # share of charts a center may gain in one cycle. Doubled records would double it
MAX_OTHER_CHARTS_PER_CENTER = 50  # charts of a type missing from CHART_TYPES, shown under Other. Really 0
MAX_UNNAMED_PER_CENTER = 5  # charts or airports without a name. Really 0
MAX_REPEATED_CHARTS_PER_CENTER = 5  # the same chart listed again at the same airport. Really 0
MIN_DIFFERENT_PDFS = 0.4  # different PDFs as a share of a center's charts. Really 0.60 to 0.75
# Airspace classes come from a file of their own. If it arrives empty, no airport is Class B or C.
# Every center has at least one such airport (ZAN has only Anchorage), and at most four in Class B.
MIN_CLASS_B_OR_C_PER_CENTER = 1
MAX_CLASS_B_PER_CENTER = 10
# Charts whose own record says that they belong to another airport or type, as a share of a center's charts. Really 0.
# See _is_misplaced in parse.py.
MAX_MISPLACED_CHARTS = 0.05
# Airports that lie in the area of another center, as a share of a center's airports. Really up to 0.26 (ZNY, which
# has PHL and others by agreement). If the FAA's file swaps two centers, it is nearly all of them.
MAX_IN_OTHER_AREAS = 0.5
# Class B and C airports without any approach or without an airport diagram, in the whole country. Really 0 of 157.
MAX_INCOMPLETE_AIRPORTS = 3
CHECK_RETRY_SECONDS = (10, 30)  # seconds to wait before asking again about charts that did not open
# The build asks the FAA for about 8 sample charts of each center. A few that do not open are only noted,
# one for every 4 centers, so that one missing PDF does not keep the whole site on old charts.
CENTERS_PER_BROKEN_CHART = 4
MAX_MISSING_CHARTS = 10  # for an offline copy: listed by the FAA, but not on its server
CORRECTION_AFTER_SECONDS = 12 * 60 * 60  # seconds after a cycle was posted from which a changed chart is a correction

# An offline copy downloads these every cycle. They cover many airports in one PDF, and
# the FAA has changed some without marking them (hot spots and LAHSO in cycle 2613).
# These are our own codes, from part 1 of CHART_TYPES.
ALWAYS_DOWNLOAD_TYPES = {"min", "hot", "lah"}
