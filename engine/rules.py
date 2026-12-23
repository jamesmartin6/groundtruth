"""Every threshold and ranking the product uses, in one place.

The /rules page renders these values, so what the user reads is what runs.
"""

FIELDS = [
    "address", "city", "state", "zip", "property_type", "beds", "baths", "sqft",
    "year_built", "lot_sqft", "list_price", "arv_estimate", "repair_estimate",
    "rent_estimate_monthly", "days_listed", "status", "listed_date",
]

LABELS = {
    "address": "Address", "city": "City", "state": "State", "zip": "ZIP",
    "property_type": "Type", "beds": "Beds", "baths": "Baths", "sqft": "Square feet",
    "year_built": "Year built", "lot_sqft": "Lot sq ft", "list_price": "List price",
    "arv_estimate": "Value after repair (est.)", "repair_estimate": "Repairs (est.)",
    "rent_estimate_monthly": "Monthly rent (est.)", "days_listed": "Days listed",
    "status": "Status", "listed_date": "Listed date", "source": "Source",
}

# A file without these columns cannot be cleaned.
REQUIRED_COLUMNS = ["address", "city", "state", "list_price", "source"]

# Other names the same column might arrive under.
HEADER_ALIASES = {
    "street": "address", "street_address": "address", "property_address": "address",
    "zip_code": "zip", "zipcode": "zip", "postal_code": "zip", "type": "property_type",
    "bedrooms": "beds", "bed": "beds", "bathrooms": "baths", "bath": "baths",
    "square_feet": "sqft", "square_footage": "sqft", "sq_ft": "sqft", "living_area": "sqft",
    "lot_size": "lot_sqft", "price": "list_price", "asking_price": "list_price",
    "arv": "arv_estimate", "repairs": "repair_estimate", "repair_cost": "repair_estimate",
    "rent": "rent_estimate_monthly", "monthly_rent": "rent_estimate_monthly",
    "dom": "days_listed", "days_on_market": "days_listed", "date_listed": "listed_date",
    "list_date": "listed_date", "data_source": "source", "feed": "source",
}

# Outside these bounds a number is treated as a typo or placeholder, not a fact.
LIMITS = {
    "list_price": (5_000, 5_000_000),
    "arv_estimate": (5_000, 10_000_000),
    "repair_estimate": (0, 2_000_000),
    "rent_estimate_monthly": (100, 50_000),
    "sqft": (300, 15_000),
    "lot_sqft": (300, 5_000_000),
    "beds": (0, 20),
    "baths": (0.5, 20),
    "year_built": (1700, 2030),
    "days_listed": (0, 3_650),
}

# A price this far from the estimated repaired value is probably missing a digit.
PRICE_TO_ARV = (0.25, 2.5)

# When sources disagree on a number by more than this share, a person decides.
# Smaller gaps go to the most trusted source.
REVIEW_GAP = {
    "list_price": 0.03,
    "sqft": 0.10,
    "arv_estimate": 0.10,
    "repair_estimate": 0.10,
    "rent_estimate_monthly": 0.10,
}

# If no source has one of these, ask a person. Only a missing price puts it on hold.
ASK_IF_MISSING = ["list_price", "zip", "sqft", "beds", "baths"]
BLOCKING_FIELDS = ["list_price"]

# Most trusted first. The county measures houses; it does not track asking prices.
PHYSICAL_TRUST = ["County Records", "Agent Spreadsheet", "Partner Feed", "Manual Entry", "Legacy System"]
MARKET_TRUST = ["Partner Feed", "Agent Spreadsheet", "Manual Entry", "County Records", "Legacy System"]
MARKET_FIELDS = [
    "list_price", "arv_estimate", "repair_estimate", "rent_estimate_monthly",
    "days_listed", "status", "listed_date",
]

SOURCES = {
    "county records": "County Records", "county": "County Records",
    "partner feed": "Partner Feed", "partner": "Partner Feed",
    "agent spreadsheet": "Agent Spreadsheet", "agent": "Agent Spreadsheet",
    "legacy": "Legacy System", "legacy system": "Legacy System",
    "manual entry": "Manual Entry", "manual": "Manual Entry",
}

# Two different addresses that match on all of these might be one house entered twice.
# They stay on hold until a person has checked them.
TWIN_FIELDS = ["city", "state", "year_built", "lot_sqft", "arv_estimate", "rent_estimate_monthly"]
STREET_SIMILARITY = 0.85

# A file this bad is held outside the clean data until someone looks at it.
HOLD_IF_REJECTED_SHARE = 0.20
HOLD_IF_NO_PRICE_SHARE = 0.40
MAX_ROWS = 5_000

PROPERTY_TYPES = {
    "single family": "Single Family", "single family home": "Single Family", "sfr": "Single Family",
    "sfh": "Single Family", "house": "Single Family", "duplex": "Duplex", "townhouse": "Townhouse",
    "townhome": "Townhouse", "condo": "Condo", "condominium": "Condo", "triplex": "Triplex",
    "fourplex": "Fourplex", "multi family": "Multi Family",
}
STATUSES = {
    "new": "New", "active": "Active", "pending": "Pending", "sold": "Sold",
    "closed": "Sold", "withdrawn": "Withdrawn", "off market": "Withdrawn",
}

# Known spellings. Near misses within the same state are matched to these.
CITIES = {
    "TX": ["Dallas", "Fort Worth", "Houston", "Austin", "San Antonio", "El Paso", "Arlington", "Plano"],
    "GA": ["Atlanta", "Savannah", "Augusta", "Marietta", "Macon", "Decatur"],
    "MO": ["Kansas City", "Saint Louis", "Springfield", "Independence", "Columbia"],
    "TN": ["Memphis", "Nashville", "Knoxville", "Chattanooga", "Clarksville"],
    "IN": ["Indianapolis", "Fort Wayne", "Evansville", "South Bend", "Bloomington"],
}
CITY_SIMILARITY = 0.85

# First three ZIP digits by state. States not listed here are not checked.
ZIP_PREFIXES = {
    "TX": [(750, 799), (885, 885)],
    "GA": [(300, 319), (398, 399)],
    "MO": [(630, 658)],
    "TN": [(370, 385)],
    "IN": [(460, 479)],
    "FL": [(320, 349)],
    "MA": [(10, 27), (55, 55)],
    "NJ": [(70, 89)],
    "CT": [(60, 69)],
}

STATE_NAMES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR",
    "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}

STREET_SUFFIXES = {
    "street": "St", "st": "St", "avenue": "Ave", "ave": "Ave", "av": "Ave", "lane": "Ln", "ln": "Ln",
    "drive": "Dr", "dr": "Dr", "boulevard": "Blvd", "blvd": "Blvd", "court": "Ct", "ct": "Ct",
    "road": "Rd", "rd": "Rd", "place": "Pl", "pl": "Pl", "circle": "Cir", "cir": "Cir",
    "terrace": "Ter", "ter": "Ter", "parkway": "Pkwy", "pkwy": "Pkwy", "way": "Way", "trail": "Trl",
    "trl": "Trl", "highway": "Hwy", "hwy": "Hwy",
}
DIRECTIONS = {
    "north": "N", "south": "S", "east": "E", "west": "W",
    "northeast": "NE", "northwest": "NW", "southeast": "SE", "southwest": "SW",
}


def trust_order(field):
    return MARKET_TRUST if field in MARKET_FIELDS else PHYSICAL_TRUST


def trust_rank(field, source):
    """Lower is more trusted. Unknown sources come last."""
    order = trust_order(field)
    return order.index(source) if source in order else len(order)
