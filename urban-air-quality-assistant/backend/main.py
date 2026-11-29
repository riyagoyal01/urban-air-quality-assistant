from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Literal
import httpx
import json
import logging
import ollama
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

app = FastAPI(title="Urban Air Quality Assistant")

cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "https://urban-air-quality-assistant-zeta.vercel.app,http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

AIR_QUALITY_URL = os.getenv(
    "AIR_QUALITY_URL",
    "https://air-quality-api.open-meteo.com/v1/air-quality",
)
LOCATION_URL = os.getenv(
    "LOCATION_URL",
    "https://geocoding-api.open-meteo.com/v1/search",
)


def positive_float_env(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
        return value if value > 0 else default
    except (TypeError, ValueError):
        return default


def positive_int_env(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        return value if 1 <= value <= 65535 else default
    except (TypeError, ValueError):
        return default


logger = logging.getLogger("urban_air_quality_assistant")


def safe_host_repr(host: str | None) -> str:
    if not host:
        return "default(http://127.0.0.1:11434)"
    import re
    return re.sub(r"://([^:@]+):([^@]+)@", r"://\1:***@", host)


def sanitize_log_text(text: str) -> str:
    import re
    cleaned = re.sub(r"Bearer\s+[^\s\"']+", "Bearer ***", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"key=[\w\.\-]+", "key=***", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"x-goog-api-key:\s*[^\s\"']+", "x-goog-api-key: ***", cleaned, flags=re.IGNORECASE)
    if OLLAMA_API_KEY and OLLAMA_API_KEY.strip():
        cleaned = cleaned.replace(OLLAMA_API_KEY.strip(), "***")
    if GEMINI_API_KEY and GEMINI_API_KEY.strip():
        cleaned = cleaned.replace(GEMINI_API_KEY.strip(), "***")
    return cleaned


OLLAMA_HOST = os.getenv("OLLAMA_HOST")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:4b")
OLLAMA_TIMEOUT_SECONDS = positive_float_env("OLLAMA_TIMEOUT_SECONDS", 60)
OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_TIMEOUT_SECONDS = positive_float_env("GEMINI_TIMEOUT_SECONDS", 60)
AIR_QUALITY_TIMEOUT_SECONDS = positive_float_env("AIR_QUALITY_TIMEOUT_SECONDS", 20)
LOCATION_TIMEOUT_SECONDS = positive_float_env("LOCATION_TIMEOUT_SECONDS", 15)
BACKEND_HOST = os.getenv("BACKEND_HOST", "127.0.0.1")
BACKEND_PORT = positive_int_env("BACKEND_PORT", 8000)

POLLUTANTS = [
    "pm2_5",
    "pm10",
    "nitrogen_dioxide",
    "ozone",
    "sulphur_dioxide",
    "carbon_monoxide",
]

@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "message": "Urban Air Quality Assistant backend is running"
    }

@app.get("/api/air-quality")
async def get_air_quality(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
):
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": ",".join(POLLUTANTS),
        "hourly": ",".join(POLLUTANTS),
        "forecast_days": 2,
        "timezone": "auto",
    }

    try:
        async with httpx.AsyncClient(timeout=AIR_QUALITY_TIMEOUT_SECONDS) as client:
            response = await client.get(AIR_QUALITY_URL, params=params)
            response.raise_for_status()
            data = response.json()

        if not isinstance(data, dict):
            raise ValueError("Open-Meteo returned invalid JSON")
        if "latitude" not in data or "longitude" not in data:
            raise KeyError("Missing location coordinates")

        raw_current = data.get("current")
        current = raw_current if isinstance(raw_current, dict) else {}
        raw_current_units = data.get("current_units")
        current_units = raw_current_units if isinstance(raw_current_units, dict) else {}
        raw_hourly = data.get("hourly")
        hourly = raw_hourly if isinstance(raw_hourly, dict) else {}
        raw_hourly_units = data.get("hourly_units")
        hourly_units = raw_hourly_units if isinstance(raw_hourly_units, dict) else {}

        normalized_current = {
            pollutant: current.get(pollutant)
            if isinstance(current.get(pollutant), (int, float)) and not isinstance(current.get(pollutant), bool)
            else None
            for pollutant in POLLUTANTS
        }
        normalized_hourly = {
            key: [
                value
                if isinstance(value, (int, float)) and not isinstance(value, bool)
                else None
                for value in hourly.get(key, [])
            ]
            if isinstance(hourly.get(key), list)
            else []
            for key in POLLUTANTS
        }
        normalized_hourly["time"] = (
            hourly.get("time")
            if isinstance(hourly.get("time"), list)
            and all(isinstance(value, str) for value in hourly.get("time"))
            else []
        )

        return {
            "location": {
                "latitude": data["latitude"],
                "longitude": data["longitude"],
                "timezone": data.get("timezone"),
            },
            "current": normalized_current,
            "current_units": {
                key: value
                for key, value in current_units.items()
                if isinstance(value, str)
            },
            "hourly": normalized_hourly,
            "hourly_units": {
                key: value
                for key, value in hourly_units.items()
                if isinstance(value, str)
            },
            "source": "Open-Meteo Air Quality API",
            "model_note": (
                "Global CAMS data has approximately 45 km spatial "
                "resolution. Values are model estimates, not local "
                "ground-station measurements."
            ),
        }

    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail="The air-quality service timed out. Please try again."
        )
    except httpx.HTTPStatusError:
        raise HTTPException(
            status_code=502,
            detail="The air-quality service returned an external API error."
        )
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(
            status_code=502,
            detail="Could not retrieve air-quality data. Please try again."
        )

@app.get("/api/search-location")
async def search_location(name: str = Query(min_length=2, max_length=100)):
    try:
        async with httpx.AsyncClient(timeout=LOCATION_TIMEOUT_SECONDS) as client:
            response = await client.get(
                LOCATION_URL,
                params={
                    "name": name,
                    "count": 5,
                    "language": "en",
                    "format": "json",
                },
            )
            response.raise_for_status()
            data = response.json()

        if not isinstance(data, dict):
            raise ValueError("Location service returned invalid JSON")
        raw_results = data.get("results")
        if raw_results is None:
            raw_results = []
        if not isinstance(raw_results, list):
            raise ValueError("Location service returned invalid results")

        return {
            "results": [
                {
                    "name": place["name"],
                    "admin1": place.get("admin1"),
                    "country": place.get("country"),
                    "latitude": place["latitude"],
                    "longitude": place["longitude"],
                }
                for place in raw_results
                if isinstance(place, dict)
                and isinstance(place.get("name"), str)
                and isinstance(place.get("latitude"), (int, float))
                and isinstance(place.get("longitude"), (int, float))
            ]
        }

    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail="Location search timed out. Please try again."
        )
    except httpx.HTTPStatusError:
        raise HTTPException(
            status_code=502,
            detail="The location service returned an external API error."
        )
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(
            status_code=502,
            detail="Location search is temporarily unavailable."
        )
    
class RecommendationRequest(BaseModel):
    pm2_5: float | None = None
    pm10: float | None = None
    ozone: float | None = None
    nitrogen_dioxide: float | None = None
    pm2_5_unit: str | None = None
    pm10_unit: str | None = None
    ozone_unit: str | None = None
    nitrogen_dioxide_unit: str | None = None
    household: str = "family_with_children"


@app.post("/api/recommendations")
def get_recommendations(request: RecommendationRequest):
    recommendations = []
    pm2_5_unit = request.pm2_5_unit or "unit not supplied"
    pm10_unit = request.pm10_unit or "unit not supplied"

    if request.pm2_5 is not None and request.pm2_5 >= 35:
        recommendations.append({
            "category": "Outdoor activities",
            "priority": "High",
            "action": "Move children's outdoor play and exercise indoors for now.",
            "reason": (
                f"PM2.5 is {request.pm2_5} {pm2_5_unit}. "
                "Fine particles can penetrate deep into the lungs."
            ),
            "alternative": "Indoor games, reading or light indoor activities."
        })
    elif request.pm2_5 is not None and request.pm2_5 >= 15:
        recommendations.append({
            "category": "Outdoor activities",
            "priority": "Not assessed",
            "action": "Check the pollution forecast before planning outdoor play.",
            "reason": (
                f"PM2.5 is {request.pm2_5} {pm2_5_unit}. "
                "Reducing unnecessary exposure is a sensible precaution."
            ),
            "alternative": "Choose shorter outdoor activities when conditions are comparatively better."
        })
    elif request.pm2_5 is None:
        recommendations.append({
            "category": "Outdoor activities",
            "priority": "Moderate",
            "action": "Check local outdoor conditions before planning children's outdoor play.",
            "reason": "The modelled outdoor PM2.5 reading is missing, so no PM2.5 threshold-based activity advice is available.",
            "alternative": "Use local official guidance or a later reading before deciding."
        })
    else:
        recommendations.append({
            "category": "Outdoor activities",
            "priority": "Low",
            "action": "Check the forecast and local conditions before outdoor play.",
            "reason": "Current modelled PM2.5 is relatively lower than our advisory thresholds.",
            "alternative": "Continue normal activities while monitoring changing conditions."
        })

    if request.pm10 is not None and request.pm10 >= 50:
        recommendations.append({
            "category": "Indoor air",
            "priority": "Moderate",
            "action": "Reduce indoor dust and avoid sweeping or dusting that raises particles.",
            "reason": f"Modelled PM10 concentration is {request.pm10} {pm10_unit}.",
            "alternative": "Use a damp cloth for cleaning and keep dusty areas undisturbed."
        })

    recommendations.append({
        "category": "Household protection",
        "priority": "Moderate",
        "action": "Avoid incense, mosquito coils, smoking and unnecessary combustion indoors.",
        "reason": "These activities can introduce additional pollutants into indoor air.",
        "alternative": "Use non-combustion alternatives where practical."
    })

    recommendations.append({
        "category": "School commute",
        "priority": "Moderate",
        "action": "Prefer less congested roads and avoid waiting beside idling vehicles.",
        "reason": "Vehicle exhaust can increase exposure to traffic-related pollution.",
        "alternative": "Choose a quieter route or a less congested pickup point."
    })

    return {
        "household": request.household,
        "recommendations": recommendations,
        "disclaimer": (
            "These are precautionary recommendations based on modelled "
            "pollutant concentrations, not an official AQI or medical advice. "
            "The thresholds are internal advisory triggers, not health standards."
        )
    }

class IndoorRequest(BaseModel):
    pm2_5: float | None = None
    pm2_5_unit: str | None = None
    has_air_purifier: bool = False
    cooking_fuel: str = "lpg"


@app.post("/api/indoor-advice")
def indoor_advice(request: IndoorRequest):
    advice = []

    if request.pm2_5 is not None and request.pm2_5 >= 35:
        advice.append({
            "title": "Keep outdoor pollution outside",
            "action": "Keep windows and doors closed during periods of elevated outdoor pollution.",
            "reason": "Outdoor fine particles can enter indoor spaces."
        })
    elif request.pm2_5 is None:
        advice.append({
            "title": "Use available readings before changing ventilation",
            "action": "Check outdoor conditions and use an indoor monitor before making ventilation decisions.",
            "reason": "The modelled outdoor PM2.5 reading is missing; indoor air was not measured."
        })
    else:
        advice.append({
            "title": "Ventilate thoughtfully",
            "action": "Ventilate when outdoor air is comparatively cleaner.",
            "reason": "Fresh-air exchange helps remove indoor pollutants, but outdoor conditions matter."
        })

    advice.append({
        "title": "Reduce indoor dust",
        "action": "Use a damp cloth or mop instead of dry dusting or sweeping.",
        "reason": "Dry cleaning can resuspend particles that people may breathe."
    })

    if request.cooking_fuel in {"wood", "coal"}:
        cooking_action = (
            "If practical, switch to electricity or LPG. While cooking, use "
            "a kitchen exhaust fan that vents outdoors, if available."
        )
        cooking_reason = (
            f"Burning {request.cooking_fuel} can generate substantial smoke "
            "and fine particles indoors."
        )
    elif request.cooking_fuel == "electricity":
        cooking_action = (
            "Use a kitchen exhaust fan that vents outdoors while cooking, "
            "and avoid overheating food or oil."
        )
        cooking_reason = (
            "Electric cooking avoids fuel-combustion emissions, but cooking "
            "can still generate particles."
        )
    elif request.cooking_fuel == "lpg":
        cooking_action = (
            "Use a kitchen exhaust fan that vents outdoors while cooking, "
            "if available."
        )
        cooking_reason = (
            "LPG burns more cleanly than solid fuels, but can still produce "
            "nitrogen dioxide and cooking particles."
        )
    else:
        cooking_action = (
            "Use a kitchen exhaust fan that vents outdoors while cooking, "
            "if available, and avoid using smoky fuels indoors."
        )
        cooking_reason = (
            "Some cooking fuels and cooking processes can generate smoke "
            "and other indoor pollutants."
        )

    advice.append({
        "title": "Reduce cooking pollution",
        "action": cooking_action,
        "reason": cooking_reason
    })

    advice.append({
        "title": "Avoid indoor smoke",
        "action": "Avoid incense, mosquito coils, smoking and unnecessary burning indoors.",
        "reason": "Combustion produces additional indoor air pollution."
    })

    if request.has_air_purifier:
        advice.append({
            "title": "Use your air purifier effectively",
            "action": "Use a correctly sized HEPA air purifier in the room where children spend the most time.",
            "reason": "HEPA filtration can reduce airborne particles when properly sized and maintained."
        })
    else:
        advice.append({
            "title": "Consider particle filtration",
            "action": "If affordable, consider a correctly sized HEPA air purifier for frequently occupied rooms.",
            "reason": "Mechanical particle filtration can reduce indoor airborne particles."
        })

    return {
        "household": "family_with_children",
        "indoor_advice": advice,
        "important_note": (
            "These are general indoor pollution reduction measures. "
            "Outdoor modelled PM2.5 does not measure indoor air quality. "
            "An indoor monitor is needed to assess indoor pollutant levels."
        )
    }


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    pm2_5: float | None = None
    pm10: float | None = None
    ozone: float | None = None
    nitrogen_dioxide: float | None = None
    sulphur_dioxide: float | None = None
    carbon_monoxide: float | None = None
    pm2_5_unit: str | None = Field(default=None, max_length=100)
    pm10_unit: str | None = Field(default=None, max_length=100)
    ozone_unit: str | None = Field(default=None, max_length=100)
    nitrogen_dioxide_unit: str | None = Field(default=None, max_length=100)
    sulphur_dioxide_unit: str | None = Field(default=None, max_length=100)
    carbon_monoxide_unit: str | None = Field(default=None, max_length=100)
    household: str = Field(max_length=100)
    has_air_purifier: bool
    cooking_fuel: str = Field(max_length=100)
    recommendations: list[dict] | None = Field(default=None, max_length=100)
    hourly_pm2_5: list[float | None] | None = Field(default=None, max_length=120)
    hourly_time: list[str] | None = Field(default=None, max_length=120)
    timezone: str | None = Field(default=None, max_length=100)
    history: list[ChatHistoryItem] = Field(default_factory=list, max_length=20)


def format_authoritative_recommendations(recommendations: list[dict] | None) -> str | None:
    if not recommendations:
        return None

    formatted = []
    for recommendation in recommendations:
        action = recommendation.get("action")
        priority = recommendation.get("priority")
        if not isinstance(action, str) or not action.strip():
            return (
                "A supplied dashboard recommendation is incomplete because it "
                "does not include an actionable direction. I cannot safely guess "
                "or add one."
            )
        if not isinstance(priority, str) or not priority.strip():
            return (
                f"- {action.strip()}\n"
                "  Priority is not supplied for this dashboard recommendation."
            )
        formatted.append(
            f"- **{priority.strip()} priority**: {action.strip()}"
        )
    return "\n".join(formatted)


def timing_question(question: str) -> bool:
    lowered = question.lower()
    return any(phrase in lowered for phrase in (
        "best time",
        "good time",
        "what time",
        "when should",
        "when can",
        "when is it safe",
        "when to go",
        "when to play",
        "time to go",
        "time to play",
        "timing",
    ))


def calculate_best_outdoor_window(
    hourly_pm2_5: list[float | None] | None,
    hourly_time: list[str] | None,
    current_pm2_5: float | None,
    pm2_5_unit: str | None,
    timezone: str | None,
) -> dict:
    unit = pm2_5_unit or "?g/m?"
    tz_label = f" ({timezone})" if timezone else ""

    if (
        not hourly_pm2_5
        or not hourly_time
        or len(hourly_pm2_5) != len(hourly_time)
    ):
        return {
            "status": "error",
            "message": (
                "Modelled hourly PM2.5 forecast data is not available, so I cannot "
                "reliably identify the best time window to go outside. Current "
                "readings should not be assumed to stay constant."
            ),
        }

    # Pair up valid entries
    valid_points = []
    for t_str, val in zip(hourly_time, hourly_pm2_5):
        if isinstance(val, (int, float)) and not isinstance(val, bool) and isinstance(t_str, str):
            try:
                # Expect ISO-like string e.g. "2026-11-28T14:00"
                hour_part = t_str[11:16] if len(t_str) >= 16 else t_str
                hour_num = int(t_str[11:13]) if len(t_str) >= 13 and t_str[11:13].isdigit() else -1
                valid_points.append({
                    "time_str": t_str,
                    "hour_part": hour_part,
                    "hour_num": hour_num,
                    "val": float(val),
                })
            except Exception:
                continue

    if len(valid_points) < 3:
        return {
            "status": "error",
            "message": (
                "Modelled hourly PM2.5 forecast data has insufficient valid readings, "
                "so I cannot reliably identify an outdoor activity window. Please check "
                "updated forecasts later."
            ),
        }

    # Evaluate 3-hour rolling windows over upcoming forecast (up to next 24 hours)
    search_points = valid_points[:24] if len(valid_points) >= 24 else valid_points
    if len(search_points) < 3:
        search_points = valid_points

    windows = []
    for i in range(len(search_points) - 2):
        chunk = search_points[i:i+3]
        avg = sum(p["val"] for p in chunk) / 3.0
        start_hour = chunk[0]["hour_num"]
        end_hour = chunk[-1]["hour_num"]
        # Prefer daylight hours (approx 07:00 to 19:00) for outdoor kids play
        is_daylight = (7 <= start_hour <= 18) and (8 <= end_hour <= 19)
        windows.append({
            "chunk": chunk,
            "avg": avg,
            "min_val": min(p["val"] for p in chunk),
            "max_val": max(p["val"] for p in chunk),
            "start_time": chunk[0]["hour_part"],
            "end_time": chunk[-1]["hour_part"],
            "is_daylight": is_daylight,
        })

    if not windows:
        return {
            "status": "error",
            "message": (
                "Could not calculate an upcoming outdoor window from the forecast. "
                "Please check back when updated hourly data is loaded."
            ),
        }

    # Sort windows: prioritize daylight if any exist, then lowest average PM2.5
    daylight_windows = [w for w in windows if w["is_daylight"]]
    candidate_windows = daylight_windows if daylight_windows else windows
    best_window = min(candidate_windows, key=lambda w: w["avg"])

    start_str = best_window["start_time"]
    end_str = best_window["end_time"]
    min_f = round(best_window["min_val"], 1)
    max_f = round(best_window["max_val"], 1)
    avg_f = round(best_window["avg"], 1)

    current_note = (
        f"Current modelled PM2.5 is {round(current_pm2_5, 1)} {unit}."
        if current_pm2_5 is not None
        else "Current PM2.5 reading was not provided."
    )

    daylight_note = " (during daylight hours)" if best_window["is_daylight"] else ""

    summary = (
        f"Calculated best outdoor window: {start_str} to {end_str}{tz_label}{daylight_note}.\n"
        f"Forecast PM2.5 in window: {min_f} to {max_f} {unit} (average ~{avg_f} {unit}).\n"
        f"Comparison: {current_note}"
    )

    return {
        "status": "ok",
        "start_time": start_str,
        "end_time": end_str,
        "timezone": timezone,
        "tz_label": tz_label,
        "min_val": min_f,
        "max_val": max_f,
        "avg_val": avg_f,
        "unit": unit,
        "current_note": current_note,
        "is_daylight": best_window["is_daylight"],
        "summary": summary,
    }


def evaluate_best_outdoor_window(
    hourly_pm2_5: list[float | None] | None,
    hourly_time: list[str] | None,
    current_pm2_5: float | None,
    pm2_5_unit: str | None,
    timezone: str | None,
) -> str:
    res = calculate_best_outdoor_window(hourly_pm2_5, hourly_time, current_pm2_5, pm2_5_unit, timezone)
    if res.get("status") != "ok":
        return res.get("message", "")
    return (
        f"If you are planning to take your kids out to the park, the best upcoming daylight window is "
        f"approximately **{res['start_time']} to {res['end_time']}**{res['tz_label']}.\n\n"
        f"- **Forecast PM2.5 in this window**: {res['min_val']} to {res['max_val']} {res['unit']} (averaging ~{res['avg_val']} {res['unit']})\n"
        f"- **Comparison**: {res['current_note']}\n\n"
        f"**Why this timing helps**: According to the hourly forecast, fine particle concentrations are at their "
        f"lowest during these hours, which reduces inhalation exposure during active play. Keep in mind that "
        f"this represents a relative minimum in particle concentration and does not declare outdoor play safe, "
        f"especially if background pollution remains elevated. Always respect high-priority safety recommendations before heading out!"
    )


def action_plan_question(question: str) -> bool:
    lowered = question.lower()
    # Do not treat indoor air improvement or general questions as the outdoor action plan
    if any(phrase in lowered for phrase in ("indoor", "purifier", "cooking", "cleaner air")):
        return False
    return any(phrase in lowered for phrase in (        "what should my family do",
        "what should we do",
        "what should i do",
        "what can my family do",
        "what can we do",
        "what can i do",
        "what do we do",
        "what do i do",
        "action plan",
        "what should my family do today",
        "what should we do today",
        "what should I do today",
        "what can we do today",
        "what can my family do today",
        "do today",
        "outdoor activity",
        "outdoor activities",
        "play outside",
    ))


def window_advice_question(question: str) -> bool:
    lowered = question.lower()
    return any(phrase in lowered for phrase in (
        "window",
        "windows",
        "open ventilation",
        "open the door",
        "open doors",
    ))


def call_ollama(messages: list[dict]) -> object:
    import inspect
    client_kwargs = {
        "host": OLLAMA_HOST,
        "timeout": OLLAMA_TIMEOUT_SECONDS,
    }
    api_key = OLLAMA_API_KEY.strip() if (OLLAMA_API_KEY and OLLAMA_API_KEY.strip()) else None
    if api_key:
        client_kwargs["headers"] = {"Authorization": f"Bearer {api_key}"}

    client = ollama.Client(**client_kwargs)
    try:
        chat_kwargs = {
            "model": OLLAMA_MODEL,
            "messages": messages,
        }
        sig = inspect.signature(client.chat)
        if "options" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
            chat_kwargs["options"] = {
                "temperature": 0.6,
                "num_predict": 2048,
            }
        return client.chat(**chat_kwargs)
    finally:
        client.close()


def validated_chat_history(history: list[ChatHistoryItem]) -> list[dict]:
    validated = []
    for item in history[-20:]:
        content = item.content.strip()
        if item.role not in ("user", "assistant") or not content:
            continue
        validated.append({"role": item.role, "content": content})
    return validated


def extract_ollama_answer(response: object) -> str | None:
    if isinstance(response, dict):
        message = response.get("message")
        if not isinstance(message, dict):
            return None
        answer = message.get("content")
    else:
        message = getattr(response, "message", None)
        answer = getattr(message, "content", None)

    if not isinstance(answer, str):
        return None
    answer = answer.strip()
    if not answer:
        return None
    if len(answer) > 20_000:
        return None
    return answer


def build_gemini_payload(messages: list[dict]) -> dict:
    system_instructions = []
    contents = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content", "")
        if not content:
            continue
        if role == "system":
            system_instructions.append(content)
        elif role == "user":
            contents.append({
                "role": "user",
                "parts": [{"text": content}]
            })
        elif role in ("assistant", "model"):
            contents.append({
                "role": "model",
                "parts": [{"text": content}]
            })
    if not contents:
        contents.append({"role": "user", "parts": [{"text": "Hello"}]})
    payload = {
        "contents": contents,
        "generationConfig": {
            "temperature": 0.6,
            "maxOutputTokens": 2048,
        }
    }
    if system_instructions:
        payload["systemInstruction"] = {
            "parts": [{"text": "\n\n".join(system_instructions)}]
        }
    return payload


def call_gemini(messages: list[dict]) -> str:
    key = GEMINI_API_KEY.strip() if (GEMINI_API_KEY and GEMINI_API_KEY.strip()) else ""
    if not key:
        raise ValueError("GEMINI_API_KEY is not configured")

    model_name = GEMINI_MODEL.strip() if (GEMINI_MODEL and GEMINI_MODEL.strip()) else "gemini-3.5-flash-lite"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": key,
    }
    payload = build_gemini_payload(messages)

    def _post(target_model: str):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}:generateContent?key={key}"
        with httpx.Client(timeout=GEMINI_TIMEOUT_SECONDS) as client:
            return client.post(url, headers=headers, json=payload)

    response = _post(model_name)
    if response.status_code == 404 and model_name != "gemini-3.5-flash-lite":
        logger.warning(
            "Gemini model '%s' returned 404; automatically falling back to 'gemini-3.5-flash-lite'",
            model_name,
        )
        response = _post("gemini-3.5-flash-lite")

    response.raise_for_status()
    data = response.json()

    candidates = data.get("candidates") if isinstance(data, dict) else None
    if not candidates or not isinstance(candidates, list):
        raise ValueError("Gemini returned invalid or missing candidates")

    first_candidate = candidates[0]
    content = first_candidate.get("content") if isinstance(first_candidate, dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    if not parts or not isinstance(parts, list):
        raise ValueError("Gemini response missing parts")

    text = parts[0].get("text") if isinstance(parts[0], dict) else None
    if not text or not isinstance(text, str):
        raise ValueError("Gemini returned empty or non-string text")

    return text


@app.post("/api/chat")
def chat(request: ChatRequest):
    recommendations_input = request.recommendations

    if window_advice_question(request.question):
        matching = []
        if recommendations_input:
            for recommendation in recommendations_input:
                searchable = " ".join(
                    str(recommendation.get(field, ""))
                    for field in ("action", "reason", "alternative", "category")
                ).lower()
                if any(term in searchable for term in (
                    "window", "windows", "ventilat", "door", "doors"
                )):
                    matching.append(recommendation)

        if matching:
            formatted = format_authoritative_recommendations(matching)
            if formatted:
                return {
                    "answer": (
                        "The dashboard's authoritative window guidance is:\n"
                        f"{formatted}"
                    )
                }
        return {
            "answer": (
                "The dashboard has not supplied a window-specific recommendation "
                "for these conditions. I cannot invent advice to open or close "
                "windows."
            )
        }

    timing_info = None
    if timing_question(request.question):
        timing_info = calculate_best_outdoor_window(
            request.hourly_pm2_5,
            request.hourly_time,
            request.pm2_5,
            request.pm2_5_unit,
            request.timezone,
        )
        # If forecast data is missing or invalid, return the clear deterministic message directly
        if timing_info.get("status") != "ok":
            return {"answer": timing_info["message"]}

    if action_plan_question(request.question):
        formatted = format_authoritative_recommendations(recommendations_input)
        if formatted:
            return {
                "answer": (
                    "The dashboard's authoritative actions are:\n"
                    f"{formatted}"
                )
            }
        return {
            "answer": (
                "No dashboard recommendations are available, so I cannot provide "
                "an authoritative action plan or invent actions."
            )
        }

    system_prompt = (
        "You are a knowledgeable, friendly, and practical urban environmental advisor. "
        "Understand the user's actual question and intent, and answer conversationally and naturally "
        "using supplied dashboard readings and actual household preferences whenever relevant. "
        "Start directly with the answer; avoid conversational filler, greetings, pleasantries, and repetitive openings such as "
        "'Based strictly on your household context' or 'Hi there!'. "
        "For simple factual questions, answer in 1-3 sentences; for action plans, use a short prioritized bullet list. "
        "Use short paragraphs and simple headings (such as ## or ###) only when genuinely useful for organizing distinct sections. "
        "Use numbered lists strictly for sequential actions or prioritized steps, and bullet points for general advice or specifications. "
        "Use tables only when a structured comparison genuinely benefits from one. "
        "Keep the presentation clean and readable: avoid excessive bold text (do not bold entire sentences or every bullet item), "
        "and avoid emojis, warning symbols, icons, or numbered emojis (such as 1️⃣). "
        "Do not repeat household context or selected preferences unless directly relevant to the question. "
        "Do not add generic disclaimers, repeated conclusions, or postscripts at the end of answers. "
        "Draw upon general environmental, meteorological, and scientific knowledge when answering educational "
        "or comparative questions. Give practical suggestions and explain why they help. "
        "When advising on air purifiers (especially for bedrooms or homes in India), explain CADR (Clean Air Delivery Rate) "
        "and Air Changes per Hour (ACH) as sizing guidance with explicit units (e.g. m?/h or CFM) and ceiling height assumptions "
        "(typically 2.4?2.7 m); explain that recommended ACH varies by context (typically 2 to 5 ACH depending on room leakiness "
        "and outdoor pollution levels) and is not a universal fixed requirement. Explain True HEPA (H13/H14) for trapping fine particulate matter (PM2.5), "
        "and activated carbon filters for absorbing VOCs, odors, and cooking fumes. Clarify that activated carbon effectiveness and capacity "
        "depend on filter design, carbon mass, and air contact time, and note that there is no universal consumer rating standard (unlike CADR for particles) "
        "for gaseous pollutant removal?never specify an arbitrary fixed carbon weight (such as 100g). Prioritize True HEPA and activated carbon; "
        "strongly caution against ozone-generating ionizers, UV-C with ozone risk, or uncertified claims. Do not invent specific brand models, "
        "prices, or store availability, but provide clear, objective buying criteria. "
        "When comparing cities (like Delhi and Mumbai), clearly distinguish long-term climatological and geographical patterns "
        "(e.g., Delhi's landlocked winter temperature inversions and crop residue smoke vs. Mumbai's coastal sea breeze ventilation and humidity) "
        "from real-time air quality. Clearly state that real-time comparative readings for other cities are not in the current dashboard. "
        "Never invent numerical pollutant ranges for other cities or make personal relocation decisions for the user. "
        "When outdoor timing calculation results are supplied in the context, explain the calculated window and reasons warmly and naturally, "
        "faithfully keeping the exact calculated time range and numbers without altering them. Explicitly distinguish the lowest-pollution "
        "forecast window from a declaration that outdoor play is safe: explain that the window only represents a relative minimum in particle concentration, "
        "and when background pollution remains elevated, outdoor play may still carry health risks. Always preserve and respect high-priority "
        "backend safety recommendations (such as moving play indoors when outdoor pollution is high), and do not override them. "
        "If critical context is missing, ask a brief, helpful follow-up question. "
        "Maintain these safety rules strictly: "
        "The supplied outdoor values are modelled outdoor estimates for the selected location, not indoor measurements. "
        "Never infer or estimate indoor pollutant concentrations from outdoor readings, and do not claim indoor air is "
        "clean or polluted without indoor measurements. "
        "Use the existing backend recommendations as the authoritative action plan: do not invent actions, alter them, "
        "or add, rename, or reinterpret their priority labels. If recommendations are not provided, do not invent a recommendation list. "
        "Clearly distinguish actual dashboard data for the selected location from general environmental knowledge. "
        "Never present general advice as a medical diagnosis or claim that an air purifier or action is medically necessary. "
        "Never invent AQI categories, health classifications, thresholds, or priorities from pollutant concentrations. "
        "Do not recommend opening windows while outdoor pollution is elevated unless a supplied recommendation explicitly supports it for the current conditions. "
        "When hourly forecast data is missing or unavailable, do not blindly recommend closing windows unless the authoritative backend recommendations for the current conditions explicitly specify it; refer to the current readings and supplied recommendations without assuming windows must always be closed. "
        "Cooking can generate particles with any fuel, including electricity. "
        "When a question poses a hypothetical scenario, answer that scenario first; keep it separate from the actual household preferences "
        "and mention actual preferences only when relevant. If a needed value is marked not provided, say so without guessing."
    )
    readings = (
        "PM2.5: "
        f"{request.pm2_5 if request.pm2_5 is not None else 'not provided'}"
        f"{' ' + request.pm2_5_unit if request.pm2_5 is not None and request.pm2_5_unit else ''}\n"
        "PM10: "
        f"{request.pm10 if request.pm10 is not None else 'not provided'}"
        f"{' ' + request.pm10_unit if request.pm10 is not None and request.pm10_unit else ''}\n"
        "Ozone: "
        f"{request.ozone if request.ozone is not None else 'not provided'}"
        f"{' ' + request.ozone_unit if request.ozone is not None and request.ozone_unit else ''}\n"
        "Nitrogen dioxide: "
        f"{request.nitrogen_dioxide if request.nitrogen_dioxide is not None else 'not provided'}"
        f"{' ' + request.nitrogen_dioxide_unit if request.nitrogen_dioxide is not None and request.nitrogen_dioxide_unit else ''}\n"
        "Sulphur dioxide: "
        f"{request.sulphur_dioxide if request.sulphur_dioxide is not None else 'not provided'}"
        f"{' ' + request.sulphur_dioxide_unit if request.sulphur_dioxide is not None and request.sulphur_dioxide_unit else ''}\n"
        "Carbon monoxide: "
        f"{request.carbon_monoxide if request.carbon_monoxide is not None else 'not provided'}"
        f"{' ' + request.carbon_monoxide_unit if request.carbon_monoxide is not None and request.carbon_monoxide_unit else ''}"
    )
    recommendations = (
        json.dumps(request.recommendations, ensure_ascii=False)
        if request.recommendations is not None
        else "not provided"
    )

    if timing_info and timing_info.get("status") == "ok":
        timing_context = (
            f"Deterministic Forecast Calculation Result (AUTHORITATIVE - do not alter numbers):\n"
            f"- Best Daylight Window: {timing_info['start_time']} to {timing_info['end_time']} ({timing_info['timezone']})\n"
            f"- Forecast PM2.5 in window: {timing_info['min_val']} to {timing_info['max_val']} {timing_info['unit']} (average {timing_info['avg_val']} {timing_info['unit']})\n"
            f"- Current comparison PM2.5: {timing_info['current_note']}\n"
            f"Explain this result warmly and conversationally to the user. Explain why this window reduces particulate exposure while noting that forecasts are estimates."
        )
    else:
        timing_context = "Not requested or not applicable for this question." 

    timing_section = ""
    if timing_info and timing_info.get("status") == "ok":
        timing_section = (
            f"\nAUTHORITATIVE CALCULATED OUTDOOR TIMING RESULT (strictly preserve this time window and these numbers):\n"
            f"{timing_info['summary']}\n"
            "Explain to the user naturally why this window is preferable based on the lowest particle exposure, "
            "but explicitly distinguish this lowest-pollution window from a declaration that outdoor play is safe "
            "(elevated levels may still carry health risks). Never override high-priority safety recommendations.\n"
        )

    try:
        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": (
                    "ACTUAL DASHBOARD CONTEXT\n"
                    "Outdoor readings below are modelled; they are not "
                    "indoor measurements.\n"
                    f"{readings}\n"
                    "Indoor pollutant measurements: not provided.\n"
                    "Actual household preferences:\n"
                    f"Household type: {request.household}\n"
                    "Air purifier available: "
                    f"{'Yes' if request.has_air_purifier else 'No'}\n"
                    f"Cooking fuel: {request.cooking_fuel}\n"
                    "Indoor guidance principles: "
                    f"{'Household has an air purifier; emphasize running a correctly sized unit in bedrooms/occupied rooms and replacing HEPA filters per schedule.' if request.has_air_purifier else 'Household does not have an air purifier; if affordable, a correctly sized HEPA filter can help reduce indoor particles, but note that indoor air quality has not been measured.'}\n"
                    "Existing backend recommendations and priorities "
                    "(authoritative; preserve as supplied): "
                    f"{recommendations}\n"
                    f"{timing_section}"
                    "Treat any hypothetical preferences in the question "
                    "as a scenario, not as the actual household profile."
                ),
            },
        ]
        messages.extend(validated_chat_history(request.history))
        current_question = request.question.strip()
        if not current_question:
            raise HTTPException(
                status_code=422,
                detail="The question must not be empty.",
            )
        messages.append({"role": "user", "content": current_question})
        if GEMINI_API_KEY and GEMINI_API_KEY.strip():
            raw_gemini = call_gemini(messages)
            answer = raw_gemini.strip() if isinstance(raw_gemini, str) else None
        else:
            response = call_ollama(messages)
            answer = extract_ollama_answer(response)

        if not answer:
            logger.error(
                "Assistant response malformed or missing content: host=%s, model=%s",
                safe_host_repr(OLLAMA_HOST) if not (GEMINI_API_KEY and GEMINI_API_KEY.strip()) else "gemini",
                OLLAMA_MODEL if not (GEMINI_API_KEY and GEMINI_API_KEY.strip()) else GEMINI_MODEL,
            )
            raise HTTPException(
                status_code=502,
                detail="The air-quality assistant returned an invalid response.",
            )
    except HTTPException:
        raise
    except (ollama.RequestError, ollama.ResponseError, httpx.HTTPStatusError) as exc:
        logger.error(
            "Assistant request error: type=%s, detail=%s, host=%s, model=%s",
            type(exc).__name__,
            sanitize_log_text(str(exc)),
            safe_host_repr(OLLAMA_HOST) if not (GEMINI_API_KEY and GEMINI_API_KEY.strip()) else "gemini",
            OLLAMA_MODEL if not (GEMINI_API_KEY and GEMINI_API_KEY.strip()) else GEMINI_MODEL,
        )
        raise HTTPException(
            status_code=503,
            detail="The air-quality assistant is temporarily unavailable.",
        ) from exc
    except httpx.TimeoutException as exc:
        timeout_val = GEMINI_TIMEOUT_SECONDS if (GEMINI_API_KEY and GEMINI_API_KEY.strip()) else OLLAMA_TIMEOUT_SECONDS
        logger.warning(
            "Assistant request timed out after %.1fs: host=%s, model=%s",
            timeout_val,
            safe_host_repr(OLLAMA_HOST) if not (GEMINI_API_KEY and GEMINI_API_KEY.strip()) else "gemini",
            OLLAMA_MODEL if not (GEMINI_API_KEY and GEMINI_API_KEY.strip()) else GEMINI_MODEL,
        )
        raise HTTPException(
            status_code=504,
            detail="The air-quality assistant timed out. Please try again.",
        ) from exc
    except (httpx.HTTPError, ConnectionError, TimeoutError) as exc:
        logger.error(
            "Assistant connection error: type=%s, detail=%s, host=%s, model=%s",
            type(exc).__name__,
            sanitize_log_text(str(exc)),
            safe_host_repr(OLLAMA_HOST) if not (GEMINI_API_KEY and GEMINI_API_KEY.strip()) else "gemini",
            OLLAMA_MODEL if not (GEMINI_API_KEY and GEMINI_API_KEY.strip()) else GEMINI_MODEL,
        )
        raise HTTPException(
            status_code=503,
            detail="The air-quality assistant is temporarily unavailable.",
        ) from exc
    except (ValueError, KeyError) as exc:
        logger.error(
            "Assistant payload error: type=%s, detail=%s",
            type(exc).__name__,
            sanitize_log_text(str(exc)),
        )
        raise HTTPException(
            status_code=502,
            detail="The air-quality assistant returned an invalid response.",
        ) from exc

    return {"answer": answer.strip()}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=BACKEND_HOST, port=BACKEND_PORT)
