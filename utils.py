import re
import codecs
import gettext
import pycountry
from text_unidecode import unidecode

def DecodeFile(payment_file):
    with open(payment_file, "rb") as f:
        rawdata = f.read()

    # UTF-16 is only recognisable by its byte order mark
    if rawdata.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return rawdata.decode("utf-16")

    # Strict UTF-8 ("-sig" drops a leading BOM); Windows-1252 umlauts are never valid UTF-8, so those files fall through to cp1252
    try:
        return rawdata.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass

    return rawdata.decode("cp1252", errors="replace")

def NoUmlauts(text):
    return (
        text.replace("ä", "ae").replace("Ä", "Ae")
            .replace("ö", "oe").replace("Ö", "Oe")
            .replace("ü", "ue").replace("Ü", "Ue")
            .replace("ß", "ss")
    )

# The characters the SEPA (EPC) standard permits in free-text fields such as
# names and remittance/reference info:
#     a-z  A-Z  0-9  and  / - ? : ( ) . , ' +  and space
# Anything outside this may be rejected or silently altered by the receiving
# bank, so every value that ends up in the SEPA XML is run through SepaClean.
_SEPA_ALLOWED = frozenset(
    "abcdefghijklmnopqrstuvwxyz"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789"
    "/-?:().,'+ "
)

def SepaClean(text):
    """Make arbitrary user text safe for SEPA transfer fields.

    German umlauts are spelled out (ae/oe/ue/ss) for readability; any other
    non-ASCII (French/Nordic/Polish/... accents, currency signs, typographic
    punctuation) is transliterated to ASCII via unidecode; '&' becomes '+';
    and every remaining character outside the SEPA-permitted set is replaced
    with a space. Runs of whitespace are then collapsed and the ends stripped.
    """
    text = unidecode(NoUmlauts(text))
    text = text.replace("&", "+")
    text = "".join(c if c in _SEPA_ALLOWED else " " for c in text)
    return re.sub(r"\s+", " ", text).strip()

def NeedsReview(raw, cleaned):
    """Return True if SepaClean changed a name by more than the routine steps."""
    expected = re.sub(r"\s+", " ", NoUmlauts(raw)).strip()
    return cleaned != expected


# Structured address text elements as (sepaxml key, label, max length per the pain.001 XSD); all are required, as is the country
ADDRESS_FIELDS = (
    ("street_name", "street", 70),
    ("building_number", "building number", 16),
    ("postcode", "post code", 16),
    ("town", "town", 35),
)

# Languages whose country names are recognised in the country field (English is always included)
_COUNTRY_LANGUAGES = ("de", "fr", "it", "es", "pt", "nl", "pl", "cs", "sk", "hu", "ro",
                      "hr", "sl", "sv", "da", "fi", "nb", "lt", "lv", "et", "tr")

# Common names and abbreviations not covered by the ISO 3166 names
_COUNTRY_ALIASES = {
    "uk": "GB", "england": "GB", "scotland": "GB", "wales": "GB", "britain": "GB",
    "greatbritain": "GB", "grossbritannien": "GB", "usa": "US", "unitedstates": "US",
    "holland": "NL", "brd": "DE", "kosovo": "XK",
}

_country_lookup = None

def _CountryKey(text):
    return re.sub(r"[^a-z0-9]", "", unidecode(text).lower())

def _BuildCountryLookup():
    """Map normalised country names (several languages) and ISO codes to alpha-2 codes."""
    translations = []
    for lang in _COUNTRY_LANGUAGES:
        try:
            translations.append(gettext.translation("iso3166-1", pycountry.LOCALES_DIR, languages=[lang]))
        except OSError:
            pass

    lookup, ambiguous = {}, set()
    for country in pycountry.countries:
        names = {getattr(country, attr, None) for attr in ("name", "official_name", "common_name")}
        for name in filter(None, names):
            for variant in [name] + [t.gettext(name) for t in translations]:
                for spelling in (variant, NoUmlauts(variant)):
                    key = _CountryKey(spelling)
                    if lookup.get(key, country.alpha_2) != country.alpha_2:
                        ambiguous.add(key)
                    lookup[key] = country.alpha_2
    for key in ambiguous:
        del lookup[key]

    for country in pycountry.countries:
        lookup[country.alpha_2.lower()] = country.alpha_2
        lookup[country.alpha_3.lower()] = country.alpha_2
    lookup.update(_COUNTRY_ALIASES)
    lookup.pop("", None)
    return lookup

def CountryCode(text):
    """Return the ISO 3166-1 alpha-2 code for a country name or code, or None if unknown."""
    global _country_lookup
    if _country_lookup is None:
        _country_lookup = _BuildCountryLookup()
    return _country_lookup.get(_CountryKey(text)) or _country_lookup.get(_CountryKey(NoUmlauts(text)))

def BuildAddress(raw):
    """Turn raw address fields into a structured SEPA address.

    raw maps the keys of ADDRESS_FIELDS plus "country" to the entered text.
    All fields must be filled; only the country is checked for correctness.
    Returns (address, changes, error): the address dict for sepaxml, (raw,
    cleaned) pairs for fields SepaClean altered or shortened, and an error
    text if a field is missing or the country is not recognised (address is
    then None).
    """
    address, changes, missing = {}, [], []
    for key, label, max_len in ADDRESS_FIELDS:
        value = (raw.get(key) or "").strip()
        cleaned = SepaClean(value)[:max_len].strip()
        if value and NeedsReview(value, cleaned):
            changes.append((value, cleaned))
        if cleaned:
            address[key] = cleaned
        else:
            missing.append(label)

    country_raw = (raw.get("country") or "").strip()
    country = CountryCode(country_raw) if country_raw else None
    if not country_raw:
        missing.append("country")

    errors = []
    if missing:
        errors.append("missing " + ", ".join(missing))
    if country_raw and country is None:
        errors.append(f"country not recognised: {country_raw}")
    if errors:
        return None, changes, "; ".join(errors)
    address["country"] = country
    return address, changes, None

def FormatAddress(address):
    """One-line address for display, e.g. 'Musterweg 1, 12345 Musterstadt, DE'."""
    if not address:
        return ""
    street = " ".join(filter(None, (address.get("street_name"), address.get("building_number"))))
    town = " ".join(filter(None, (address.get("postcode"), address.get("town"))))
    return ", ".join(filter(None, (street, town, address.get("country"))))
