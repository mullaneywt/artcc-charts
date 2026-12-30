"""Small made-up FAA files, for tests that must run without the network."""

import os
import zipfile
from pathlib import Path

# The outer part of the chart index. The airports go in the middle.
XML = """<?xml version="1.0" encoding="utf-8"?>
<digital_tpp {cycle_name}="{cycle}" from_edate="0901Z  11/26/26" to_edate="0901Z  12/24/26">
{states}</digital_tpp>
"""


def record(code, name, pdf, action="", filed=""):
    """Return the XML for one made-up chart."""
    return (f"<record><chartseq>1</chartseq><chart_code>{code}</chart_code><chart_name>{name}</chart_name>"
            f"<useraction>{action}</useraction><pdf_name>{pdf}</pdf_name>"
            f"<faanfd18>{filed}</faanfd18></record>")


# Each airport is here to test something. If you add one, tests that compare whole lists change:
# DEN  every kind of chart, one with two pages, a withdrawn chart, and an unknown type (XYZ)
# COS  Class C, and the FAA's newer STR code for arrivals
# AKO  no airspace class but a control tower, so it counts as Class D
# 9V5  no ICAO code, and an identifier that starts with a number
# CLE, ANC   airports in two other centers
# HNL  a facility that is left out on purpose. NWR has no center at all
AIRPORTS = [  # state, city, name, ident, icao, center, class, records
    ("CO", "DENVER", "DENVER INTL", "DEN", "KDEN", "ZDV", "B", [
        record("DP", "PLAINS TWO", "09077PLAINS.PDF", filed="PLAIN2.PLAIN"),
        record("STAR", "AALLE FOUR (RNAV)", "09077AALLE.PDF", filed="AALLE.AALLE4"),
        record("STAR", "AALLE FOUR (RNAV), CONT.1", "09077AALLE_C.PDF", filed="AALLE.AALLE4"),
        record("IAP", "ILS OR LOC RWY 07", "09077IL7.PDF"),
        record("MIN", "TAKEOFF MINIMUMS", "SW1TO.PDF"),
        record("APD", "AIRPORT DIAGRAM", "09077AD.PDF"),
        record("IAP", "GONE RWY 09", "DELETED_JOB.PDF", "D"),
        record("XYZ", "NEW KIND", "09077XYZ.PDF")]),
    ("CO", "COLORADO SPRINGS", "CITY OF COLORADO SPRINGS MUNI", "COS", "KCOS", "ZDV", "C",
     [record("STR", "DBRRY ONE", "DBRRY.PDF")]),
    ("CO", "AKRON", "COLORADO PLAINS RGNL", "AKO", "KAKO", "ZDV", "", [record("IAP", "RNAV (GPS) RWY 29", "R29.PDF")]),
    ("NE", "RUSHVILLE", "MODISETT", "9V5", "", "ZDV", "", [record("IAP", "RNAV (GPS) RWY 14", "R14.PDF")]),
    ("OH", "CLEVELAND", "CLEVELAND-HOPKINS INTL", "CLE", "KCLE", "ZOB", "B", [record("APD", "AIRPORT DIAGRAM", "CLEAD.PDF")]),
    ("AK", "ANCHORAGE", "TED STEVENS ANCHORAGE INTL", "ANC", "PANC", "ZAN", "C", [record("APD", "AIRPORT DIAGRAM", "ANCAD.PDF")]),
    ("HI", "HONOLULU", "DANIEL K INOUYE INTL", "HNL", "PHNL", "ZHN", "B", [record("APD", "AIRPORT DIAGRAM", "HNLAD.PDF")]),
    ("XX", "NOWHERE", "NOWHERE", "NWR", "", "", "", [record("APD", "AIRPORT DIAGRAM", "NWRAD.PDF")]),
]

# The approach controls: D01 is a TRACON, COS is in the tower there, and ZDV is a center. The FAA writes a
# sentence in place of a code for some airports. The first line is a heliport that DEN must win over.
CONTROLS = """"FACILITY_ID","SITE_TYPE_CODE","FACILITY_TYPE","FACILITY_NAME","CITY","APCH_P_PROVIDER","APCH_P_PROV_TYPE_CD"
"DEN","A","ATCT","DENVER INTL","DENVER","D01","T"
"DEN","H","NON-ATCT","DENVER HELIPORT","DENVER","COS","A"
"D01","","TRACON","DENVER TRACON","DENVER","",""
"COS","A","ATCT-TRACON","CITY OF COLORADO SPRINGS MUNI","COLORADO SPRINGS","COS","A"
"AKO","A","ATCT","COLORADO PLAINS RGNL","AKRON","D01","T"
"9V5","A","NON-ATCT","MODISETT","RUSHVILLE","D01","T"
"CLE","A","ATCT","CLEVELAND-HOPKINS INTL","CLEVELAND","APCH/P CALL IS TORONTO","S"
"ANC","A","ATCT","TED STEVENS ANCHORAGE INTL","ANCHORAGE","ZAN","C"
"ZAN","","ARTCC","ANCHORAGE","ANCHORAGE","",""
"""

# Runways: DEN has two that cross, and COS only one. H1 is a helipad, AKO has a direction the FAA does not list,
# and the first line is a heliport that must not count.
RUNWAYS = """"ARPT_ID","SITE_TYPE_CODE","RWY_END_ID","TRUE_ALIGNMENT","LAT_DECIMAL","LONG_DECIMAL"
"DEN","H","07","5","10","20"
"DEN","A","07","90","39.84094505","-104.72665638"
"DEN","A","25","271","39.84065741","-104.68393644"
"DEN","A","16R","181","39.89579694","-104.6960835"
"DEN","A","34L","1","",""
"DEN","A","H1","","",""
"COS","A","17","180","",""
"COS","A","35","360","",""
"AKO","A","11","118","",""
"AKO","A","29","298","",""
"AKO","A","02","","",""
"""


# Where the airports are, and the boundaries of two centers. ZDV's is a square around DEN and COS, but not AKO and 9V5,
# which are under ZDV and outside it. The high and the low one are the same. ZAN crosses 180 degrees. The points are out
# of order, and the last line is oceanic.
PLACES = {"DEN": (39.8617, -104.6732), "COS": (38.8058, -104.7008), "AKO": (40.1756, -103.222), "9V5": (42.7375, -102.4447),
          "ANC": (61.1741, -149.9982)}
BOUNDARIES = """"LOCATION_ID","ALTITUDE","TYPE","POINT_SEQ","LAT_DECIMAL","LONG_DECIMAL"
"ZDV","HIGH","ARTCC","20","41","-104"
"ZDV","HIGH","ARTCC","10","41.00000001","-109"
"ZDV","HIGH","ARTCC","30","37","-104"
"ZDV","HIGH","ARTCC","40","37","-109"
"ZDV","LOW","ARTCC","10","41","-109"
"ZDV","LOW","ARTCC","20","41","-104"
"ZDV","LOW","ARTCC","30","37","-104"
"ZDV","LOW","ARTCC","40","37","-109"
"ZAN","LOW","ARTCC","10","70","-140"
"ZAN","LOW","ARTCC","20","50","-140"
"ZAN","LOW","ARTCC","30","50","170"
"ZAN","LOW","ARTCC","40","70","170"
"ZAN","UNLIMITED","CTA/FIR","10","80","-140"
"""

# Navaids: the VOT shares the identifier of the Denver VOR and must be left out, as must PLACELESS, which has no
# position. AA is both an NDB and a VOR, and the FAA writes the frequency of the last without its zero.
NAVAIDS = """"NAV_ID","NAV_TYPE","NAV_STATUS","NAME","CITY","STATE_CODE","LOW_ALT_ARTCC_ID","LAT_DECIMAL","LONG_DECIMAL","CHAN","FREQ"
"DEN","VOT","OPERATIONAL IFR","DENVER","DENVER","CO","",39.870467,-104.65483177,"",110
"DEN","VOR/DME","OPERATIONAL RESTRICTED","DENVER","DENVER","CO","ZDV",39.81251405,-104.66074008,"126X",117.9
"AA","NDB","SHUTDOWN","KENIE","FARGO","ND","ZMP",47.00905216,-96.8151835,"",365
"AA","VORTAC","OPERATIONAL IFR","ALPHA","AKRON","CO","ZDV",40.1,-103.1,"57X",112
"GLD","VORTAC","OPERATIONAL IFR","GOODLAND","GOODLAND","KS","ZDV",39.38,-101.69,"98X",115.1
"GLD","VORTAC","OPERATIONAL IFR","GOODLAND","FAR AWAY","AK","ZAN",60.0,-150.0,"98X",115.1
"PL","VOR","OPERATIONAL IFR","PLACELESS","","","","","","",113
"""

# Fixes: the last two have an identifier or a position that makes no sense.
FIXES = """"FIX_ID","LAT_DECIMAL","LONG_DECIMAL","ARTCC_ID_LOW"
"BAYLR",39.55333055,-105.61834444,"ZDV"
"AAALL",42.12018888,-71.14176111,"ZBW"
"AALLE",40.45,-103.75,"ZDV"
"CRUNK",40.0,-104.5,"ZDV"
"PLAIN",39.86,-104.3,"ZDV"
"</SCR",40,-100,"ZDV"
"FARRR",140,-100,"ZDV"
"""

# The routes of PLAINS TWO and AALLE FOUR. DEN is in the middle, and one degree
# north is 60 NM. AALLE comes from the northeast, and PLAINS goes east. It ends at a
# VORTAC that shares its name with one far away, and its points are listed out of order. NOT ASSIGNED is what the FAA calls procedures without a code.
ROUTE_COLUMNS = '"ROUTE_PORTION_TYPE","ROUTE_NAME","BODY_SEQ","TRANSITION_COMPUTER_CODE","POINT_SEQ","POINT","POINT_TYPE","ARPT_RWY_ASSOC"'
ARRIVALS = f""""STAR_COMPUTER_CODE",{ROUTE_COLUMNS}
"AALLE.AALLE4","BODY","AALLE-CRUNK",1,"",10,"AALLE","WP   ","DEN/25, DEN/26"
"AALLE.AALLE4","BODY","AALLE-CRUNK",1,"",20,"CRUNK","WP   ","DEN/25, DEN/26"
"""
DEPARTURES = f""""DP_COMPUTER_CODE",{ROUTE_COLUMNS}
"PLAIN2.PLAIN","TRANSITION","GOODLAND",1,"PLAIN2.GLD",20,"GLD","VORTAC",""
"PLAIN2.PLAIN","TRANSITION","GOODLAND",1,"PLAIN2.GLD",10,"PLAIN","RP   ",""
"PLAIN2.PLAIN","BODY","PLAIN",1,"",10,"PLAIN","RP   ","DEN"
"NOT ASSIGNED","BODY","AALLE",1,"",10,"AALLE","WP   ","DEN"
"""


def link_folder(link: Path, target: Path):
    """Make a link to a folder that belongs to an ordinary user, also when root runs the tests.

    The build trusts links that root made, because some systems have them by design. The tests that
    expect a link to be refused would fail as root without this.
    """
    link.symlink_to(target, target_is_directory=True)
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        os.chown(link, 65534, -1, follow_symlinks=False)  # 65534 is usually called "nobody"


def write(folder: Path, cycle="2612", cycle_name="cycle", index_edit=lambda text: text) -> dict[str, Path]:
    """Write made-up versions of the FAA files and return where each one is."""
    folder.mkdir(parents=True, exist_ok=True)
    states = "".join(
        f'<state_code ID="{state}"><city_name ID="{city}"><airport_name ID="{name}" apt_ident="{ident}" '
        f'icao_ident="{icao}" alnum="{9077 if ident == "DEN" else ""}">{"".join(records)}</airport_name></city_name></state_code>\n'
        for state, city, name, ident, icao, _, _, records in AIRPORTS)
    files = {"metafile": folder / "metafile.xml", "airports": folder / "apt.zip", "airspace": folder / "cls_arsp.zip",
             "control": folder / "atc.zip", "boundaries": folder / "arb.zip", "fixes": folder / "fix.zip",
             "navaids": folder / "nav.zip", "arrivals": folder / "star.zip", "departures": folder / "dp.zip"}
    files["metafile"].write_text(index_edit(XML.format(cycle=cycle, cycle_name=cycle_name, states=states)))
    # The extra DEN row is a heliport with the same identifier, which the real airport must win over.
    rows = ['"ARPT_ID","SITE_TYPE_CODE","RESP_ARTCC_ID","TWR_TYPE_CODE","LAT_DECIMAL","LONG_DECIMAL"',
            '"DEN","H","ZLA","NON-ATCT","10","10"']
    rows += [f'"{a[3]}","A","{a[5]}","{"ATCT" if a[3] == "AKO" else "NON-ATCT"}",'
             + ",".join(f'"{degrees}"' for degrees in PLACES.get(a[3], ("", ""))) for a in AIRPORTS]
    with zipfile.ZipFile(files["airports"], "w") as archive:
        archive.writestr("APT_BASE.csv", "\n".join(rows))
        archive.writestr("APT_RWY_END.csv", RUNWAYS)
    rows = ['"ARPT_ID","CLASS_B_AIRSPACE","CLASS_C_AIRSPACE","CLASS_D_AIRSPACE"']
    rows += [f'"{a[3]}",' + ",".join('"Y"' if a[6] == letter else '""' for letter in "BCD") for a in AIRPORTS]
    with zipfile.ZipFile(files["airspace"], "w") as archive:
        archive.writestr("CLS_ARSP.csv", "\n".join(rows))
    with zipfile.ZipFile(files["control"], "w") as archive:
        archive.writestr("ATC_BASE.csv", CONTROLS)
    for name, member, text in (("boundaries", "ARB_SEG.csv", BOUNDARIES), ("fixes", "FIX_BASE.csv", FIXES),
                               ("navaids", "NAV_BASE.csv", NAVAIDS), ("arrivals", "STAR_RTE.csv", ARRIVALS),
                               ("departures", "DP_RTE.csv", DEPARTURES)):
        with zipfile.ZipFile(files[name], "w") as archive:
            archive.writestr(member, text)
    return files
