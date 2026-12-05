"""Map footprints, static landmarks and NOAA WMS products for the widget."""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Product:
    workspace: str
    layer: str
    label: str

    @property
    def url(self):
        return f"https://opengeo.ncep.noaa.gov/geoserver/{self.workspace}/ows"


KRAX = Product("krax", "krax_sr_bref", "KRAX")
MOSAIC = Product("conus", "conus_bref_qcd", "MRMS QC")


@dataclass(frozen=True)
class View:
    title: str
    bounds: tuple
    geography: str
    cities: tuple
    product: Product


CENTRAL = View("Central North Carolina", (-80.5, 33.7, -75.5, 37.3), "geography.json", (
    ("Raleigh", -78.638, 35.780), ("Durham", -78.899, 35.994),
    ("Greensboro", -79.791, 36.073), ("Fayetteville", -78.879, 35.053),
    ("Greenville", -77.366, 35.613), ("Wilmington", -77.945, 34.226),
    ("Norfolk", -76.286, 36.851), ("Roanoke Rapids", -77.655, 36.462),
    ("New Bern", -77.044, 35.109), ("South Hill", -78.129, 36.727),
    ("Danville", -79.395, 36.586),
), MOSAIC)

TRIANGLE = View("Research Triangle", (-79.27, 35.54, -78.37, 36.18), "triangle.json", (
    ("Chapel Hill", -79.056, 35.913), ("Durham", -78.899, 35.994),
    ("Raleigh", -78.638, 35.780), ("Cary", -78.781, 35.792),
    ("Apex", -78.850, 35.733), ("Hillsborough", -79.099, 36.075),
    ("Wake Forest", -78.510, 35.980), ("Pittsboro", -79.178, 35.720),
    ("Fuquay-Varina", -78.800, 35.584), ("Clayton", -78.456, 35.651),
), MOSAIC)

SOUTHEAST = View("New Orleans to New York", (-92.0, 28.3, -71.6, 42.7), "southeast.json", (
    ("New Orleans", -90.072, 29.951), ("New York", -74.006, 40.713),
    ("Philadelphia", -75.165, 39.953), ("Washington", -77.037, 38.908),
    ("Raleigh", -78.638, 35.780), ("Charlotte", -80.843, 35.227),
    ("Atlanta", -84.388, 33.749), ("Nashville", -86.782, 36.163),
    ("Jacksonville", -81.656, 30.332), ("Memphis", -90.049, 35.150),
    ("Pittsburgh", -79.996, 40.441), ("Cincinnati", -84.512, 39.103),
), MOSAIC)

VIEWS = {"central": CENTRAL, "triangle": TRIANGLE, "southeast": SOUTHEAST}

# The detailed single-station view can be rendered separately on demand.
STATION = replace(CENTRAL, product=KRAX)
