"""
Current weather for the fox weather screen. Free services without keys:
- ViaCEP turns a Brazilian postal code (CEP) into a city and state,
- Open-Meteo geocoding turns a city name into coordinates, and Open-Meteo forecast gives the current conditions.
Only the location the user typed (or its coordinates) leaves the PC.
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from collections.abc import Callable

USER_AGENT = "KitsunePixel/1.0"
TIMEOUT = 10
REFRESH_SECONDS = 15 * 60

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
    return out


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
DEFAULT_LOOK = {"character": "fox", "layout": "scene", "unit": "C", "react": True}


def to_unit(celsius, unit: str):
    if celsius is None:
        return None
    return round(celsius * 9 / 5 + 32) if unit == "F" else round(celsius)
