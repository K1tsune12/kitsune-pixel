"""
Current weather for the fox weather screen. Free services without keys:
- ViaCEP turns a Brazilian postal code (CEP) into a city and state,
- Open-Meteo geocoding turns a city name into coordinates, and Open-Meteo forecast gives the current conditions,
- the nearest airport's weather report (METAR, from aviationweather.gov) says what the sky really is right now: a
  forecast model can show a storm for this hour while the sun is out.
Only the location the user typed (or its coordinates) leaves the PC.
"""
from __future__ import annotations

import json
import math
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from collections.abc import Callable

USER_AGENT = "KitsunePixel/1.0"
TIMEOUT = 10
REFRESH_MINUTES = (5, 10, 15, 30)  # how often the weather is fetched again, the user's pick (weatherLook.refresh)
REFRESH_SECONDS = 10 * 60  # the default
RETRY_PARTIAL_SECONDS = 3 * 60  # the airport's report could not be read: the forecast's guess is used until then
FRESH_ON_OPEN_SECONDS = 2 * 60  # opening the app fetches it again unless it is newer than this

STATES = {
    "AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará",
    "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso",
    "MS": "Mato Grosso do Sul", "MG": "Minas Gerais", "PA": "Pará", "PB": "Paraíba", "PR": "Paraná",
    "PE": "Pernambuco", "PI": "Piauí", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
    "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina", "SP": "São Paulo",
    "SE": "Sergipe", "TO": "Tocantins",
}

Fetch = Callable[[str], dict]


def http_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))


def _fold(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", text or "") if unicodedata.category(ch) != "Mn").lower()


def _geocode(name: str, fetch: Fetch, state: str | None = None) -> dict:
    query = urllib.parse.urlencode({"name": name, "count": 10, "language": "pt", "format": "json"})
    results = fetch(f"https://geocoding-api.open-meteo.com/v1/search?{query}").get("results") or []
    if state:
        wanted = _fold(STATES.get(state, state))
        matching = [r for r in results if r.get("country_code") == "BR" and _fold(r.get("admin1", "")) == wanted]
        results = matching or [r for r in results if r.get("country_code") == "BR"] or results
    if not results:
        raise ValueError(f"Não achei nenhum lugar chamado {name}")
    best = results[0]
    region = state or best.get("admin1") or best.get("country") or ""
    label = f"{best['name']}, {region}" if region and region != best["name"] else best["name"]
    return {"name": label, "lat": round(float(best["latitude"]), 4), "lon": round(float(best["longitude"]), 4)}


def resolve(query: str, fetch: Fetch = http_json) -> dict:
    """A CEP (8 digits, with or without the dash) or a city name, to {name, lat, lon}."""
    query = " ".join(str(query or "").split())
    if not query:
        raise ValueError("Digite um CEP ou o nome da cidade")
    digits = re.sub(r"\D", "", query)
    if re.fullmatch(r"\d{5}-?\d{3}", query) and len(digits) == 8:
        try:
            place = fetch(f"https://viacep.com.br/ws/{digits}/json/")
        except Exception as error:
            raise ValueError(f"Não consegui consultar o CEP ({error})") from None
        if place.get("erro") or not place.get("localidade"):
            raise ValueError("CEP não encontrado")
        return _geocode(place["localidade"], fetch, place.get("uf"))
    try:
        return _geocode(query, fetch)
    except ValueError:
        raise
    except Exception as error:
        raise ValueError(f"Não consegui procurar o lugar ({error})") from None


def _hhmm(stamp) -> str | None:
    """Open-Meteo's local "2026-12-09T05:31" to "05:31"."""
    text = str(stamp or "")
    return text[11:16] if len(text) >= 16 else None


def _num(value, digits: int = 0):
    try:
        number = round(float(value), digits)
    except (TypeError, ValueError):
        return None
    return int(number) if digits == 0 else number


def current(lat: float, lon: float, fetch: Fetch = http_json) -> dict:
    """The weather now plus today's range and the next days, all from one free Open-Meteo call."""
    query = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 4, "wind_speed_unit": "kmh",
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,is_day,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset,"
                 "uv_index_max",
    })
    try:
        answer = fetch(f"https://api.open-meteo.com/v1/forecast?{query}")
        data = answer["current"]
    except Exception as error:
        raise ValueError(f"Não consegui buscar o clima ({error})") from None
    code = int(data.get("weather_code", 0))
    temp = round(float(data["temperature_2m"]))
    out = {"temp": temp, "code": code, "kind": kind_of(code), "isDay": bool(data.get("is_day", 1)),
           "label": LABELS[kind_of(code)], "fetched": time.time(),
           "feels": _num(data.get("apparent_temperature")), "humidity": _num(data.get("relative_humidity_2m")),
           "wind": _num(data.get("wind_speed_10m"))}
    if out["feels"] is None:
        out["feels"] = temp
    daily = answer.get("daily") or {}

    def column(name: str) -> list:
        values = daily.get(name)
        return values if isinstance(values, list) else []

    dates = column("time")
    days = []
    for i, date in enumerate(dates):
        def at(name, digits=0):
            values = column(name)
            return _num(values[i], digits) if i < len(values) else None
        day_code = at("weather_code") or 0
        days.append({"date": str(date), "code": day_code, "kind": kind_of(day_code), "high": at("temperature_2m_max"),
                     "low": at("temperature_2m_min"), "rain": at("precipitation_probability_max"),
                     "uv": at("uv_index_max", 1)})
    if days:
        today = days[0]
        out.update({"high": today["high"], "low": today["low"], "rain": today["rain"], "uv": today["uv"],
                    "sunrise": _hhmm(column("sunrise")[0] if column("sunrise") else None),
                    "sunset": _hhmm(column("sunset")[0] if column("sunset") else None)})
        out["days"] = days[1:4]
    reports = _metar_reports(lat, lon, fetch)
    if reports is None:  # the report could not be fetched (not "no airport near"): try again soon
        out["partial"] = True
    seen = _nearest_report(reports or [], lat, lon)
    if seen:
        out.update(kind=seen["kind"], label=LABELS[seen["kind"]], observed=seen["station"])
        if seen.get("temp") is not None:
            out["temp"] = seen["temp"]
    return out


METAR_URL = "https://aviationweather.gov/api/data/metar"
METAR_RANGE_KM = 30
METAR_MAX_AGE = 2 * 3600


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    a = (math.sin(math.radians(lat2 - lat1) / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
         * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 6371 * 2 * math.asin(math.sqrt(a))


def metar_kind(report: dict) -> str | None:
    """What a METAR says about the sky at the station: its weather group first (vicinity groups are left out,
    they are not here), then the clouds. None when the report says neither."""
    weather = [w for w in str(report.get("wxString") or "").split() if not w.startswith("VC")]
    text = " ".join(weather)
    if "TS" in text:
        return "storm"
    if any(k in text for k in ("SN", "SG", "PL", "GR", "GS")) and "RA" not in text:
        return "snow"
    if any(k in text for k in ("RA", "DZ", "SH", "UP")):
        return "rain"
    if "FG" in text:
        return "fog"
    covers = [str(c.get("cover", "")) for c in report.get("clouds") or [] if isinstance(c, dict)]
    covers.append(str(report.get("cover") or ""))
    if any(c in ("OVC", "OVX", "BKN") for c in covers):
        return "cloudy"
    if any(c in ("FEW", "SCT") for c in covers):
        return "partly"
    if any(c in ("SKC", "CLR", "NSC", "NCD", "CAVOK", "CAVU") for c in covers):
        return "clear"
    return None


def _metar_reports(lat: float, lon: float, fetch: Fetch) -> list | None:
    """The airports' reports around the place, or None when the service could not be reached or read."""
    box = 0.35  # degrees, a little more than the range
    corners = ",".join(f"{v:.3f}" for v in (lat - box, lon - box, lat + box, lon + box))
    query = urllib.parse.urlencode({"bbox": corners, "format": "json"}, safe=",")  # the service wants plain commas
    try:
        reports = fetch(f"{METAR_URL}?{query}")
    except Exception:
        return None
    return reports if isinstance(reports, list) else None


def observed(lat: float, lon: float, fetch: Fetch = http_json, now: float | None = None) -> dict | None:
    """The newest report of the nearest airport within METAR_RANGE_KM, if it is recent and readable. Any failure
    means no report: the forecast's own idea of now is used then."""
    return _nearest_report(_metar_reports(lat, lon, fetch) or [], lat, lon, now)


def _nearest_report(reports: list, lat: float, lon: float, now: float | None = None) -> dict | None:
    now = time.time() if now is None else now
    best = None
    for report in reports:
        try:
            distance = _km(lat, lon, float(report["lat"]), float(report["lon"]))
            age = now - float(report["obsTime"])
        except (KeyError, TypeError, ValueError):
            continue
        kind = metar_kind(report)
        if distance > METAR_RANGE_KM or age > METAR_MAX_AGE or kind is None:
            continue
        if best is None or distance < best[0]:
            temp = report.get("temp")
            best = (distance, {"kind": kind, "station": str(report.get("icaoId") or ""),
                               "temp": round(float(temp)) if isinstance(temp, (int, float)) else None})
    return best[1] if best else None


def kind_of(code: int) -> str:
    """WMO weather codes as Open-Meteo reports them, folded into the icons the screen can draw."""
    if code == 0:
        return "clear"
    if code in (1, 2):
        return "partly"
    if code == 3:
        return "cloudy"
    if code in (45, 48):
        return "fog"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "storm"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    return "cloudy"


LABELS = {"clear": "Céu limpo", "partly": "Poucas nuvens", "cloudy": "Nublado", "fog": "Neblina",
          "rain": "Chuva", "snow": "Neve", "storm": "Tempestade"}

LAYOUTS = ("fox", "info", "scene")
DEFAULT_LOOK = {"character": "fox", "layout": "scene", "unit": "C", "react": True, "refresh": REFRESH_SECONDS // 60}


def refresh_minutes(value) -> int:
    """The user's pick of how often to fetch the weather, kept to the offered choices."""
    try:
        value = int(value)
    except (TypeError, ValueError):
        return REFRESH_SECONDS // 60
    return value if value in REFRESH_MINUTES else REFRESH_SECONDS // 60


def max_age(data: dict, look: dict) -> int:
    """Seconds until a fetched weather is fetched again: the user's pick, or a few minutes when the airport's report
    was missing because the service failed."""
    seconds = refresh_minutes(look.get("refresh")) * 60
    return min(seconds, RETRY_PARTIAL_SECONDS) if data.get("partial") else seconds


def to_unit(celsius, unit: str):
    if celsius is None:
        return None
    return round(celsius * 9 / 5 + 32) if unit == "F" else round(celsius)
