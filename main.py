
import os
import json
import time
import re
from pathlib import Path
from typing import List

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

BASE_DIR = Path(__file__).resolve().parent
SCENARIO_FILE = BASE_DIR / "scenarios" / "scenarios.json"

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL")

API_KEY = os.getenv("GEMINI_API_KEY")

app = FastAPI(title="Зона развития — педагогический ИИ-тренажёр")

with open(SCENARIO_FILE, "r", encoding="utf-8") as f:
    SCENARIOS = json.load(f)

app.mount(
    "/static",
    StaticFiles(directory=BASE_DIR / "static"),
    name="static"
)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    scenario_id: str
    history: List[ChatMessage] = Field(default_factory=list)
    teacher_message: str = Field(min_length=1, max_length=2000)


class EvaluateRequest(BaseModel):
    scenario_id: str
    history: List[ChatMessage]


def get_client():
    if not API_KEY:
        raise HTTPException(
            status_code=503,
            detail="На сервере не настроен GEMINI_API_KEY."
        )

    return genai.Client(api_key=API_KEY)


def scenario_by_id(scenario_id):
    for scenario in SCENARIOS:
        if scenario["id"] == scenario_id:
            return scenario

    raise HTTPException(
        status_code=404,
        detail="Сценарий не найден."
    )


def is_temporary_error(exc):
    message = str(exc).lower()

    temporary_markers = [
        "503",
        "429",
        "500",
        "502",
        "504",
        "unavailable",
        "high demand",
        "resource exhausted",
        "rate limit",
        "temporarily unavailable",
        "internal server error"
    ]

    return any(marker in message for marker in temporary_markers)


def generate_with_retry(client, model, prompt):
    last_error = None

    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.7
                )
            )

            result = (response.text or "").strip()

            if not result:
                raise RuntimeError("Gemini вернула пустой ответ.")

            return result

        except Exception as exc:
            last_error = exc

            if not is_temporary_error(exc):
                raise

            if attempt < 2:
                time.sleep(2 ** (attempt + 1))

    raise last_error


def call_model(prompt: str) -> str:
    client = get_client()

    models = [MODEL]

    if FALLBACK_MODEL and FALLBACK_MODEL != MODEL:
        models.append(FALLBACK_MODEL)

    last_error = None

    for model in models:
        try:
            return generate_with_retry(client, model, prompt)

        except Exception as exc:
            last_error = exc

            if not is_temporary_error(exc):
                raise HTTPException(
                    status_code=502,
                    detail=f"Ошибка обращения к ИИ: {str(exc)[:300]}"
                )

    raise HTTPException(
        status_code=503,
        detail=(
            "ИИ временно перегружен. "
            "Попробуйте отправить реплику через некоторое время. "
            f"Последняя ошибка: {str(last_error)[:200]}"
        )
    )


@app.get("/")
def home():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api/scenarios")
def scenarios():
    return [
        {
            "id": s["id"],
            "subject": s["subject"],
            "grade": s["grade"],
            "title": s["title"],
            "topic": s["topic"],
            "opening": s["opening"]
        }
        for s in SCENARIOS
    ]


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "model": MODEL,
        "fallback_configured": bool(FALLBACK_MODEL),
        "api_key_configured": bool(API_KEY),
        "scenarios_loaded": len(SCENARIOS)
    }


@app.post("/api/chat")
def chat(request: ChatRequest):
    scenario = scenario_by_id(request.scenario_id)

    transcript = "\n".join(
        ("Учитель: " if m.role == "teacher" else "Ученик: ")
        + m.content
        for m in request.history[-16:]
    )

    prompt = f"""
Ты играешь ТОЛЬКО роль школьника в педагогической симуляции
для подготовки будущих учителей.

Не выходи из роли ученика, не оценивай учителя,
не раскрывай скрытый профиль и не сообщай методические подсказки.

Сценарий: {scenario['subject']}, {scenario['grade']} класс.
Тема: {scenario['topic']}.
Учебная задача: {scenario['task']}

Скрытый профиль ученика (не раскрывать):
{scenario['student_profile']}

Начальное затруднение:
{scenario['difficulty']}

Правила поведения:
- Отвечай естественно, коротко, возрастным языком ученика 12–15 лет.
- Учитывай всю историю диалога и предыдущие реплики учителя.
- Не соглашайся автоматически и не выдавай правильный ответ сразу.
- Если вопрос учителя слишком сложный или непонятный,
  попроси объяснить иначе.
- Если помощь направляет к рассуждению, попробуй рассуждать,
  иногда ошибаясь.
- Если учитель сообщает готовый ответ, можешь повторить его,
  но не изображай глубокое понимание без проверки.
- Не придумывай факты, отсутствующие в учебном задании.
- Не делай каждый ответ одинаковым по структуре.

История:
{transcript}

Новая реплика учителя:
{request.teacher_message}

Ответь одной репликой от лица ученика.
Не добавляй заголовок или пояснение.
"""

    answer = call_model(prompt)

    return {"student_message": answer}


@app.post("/api/evaluate")
def evaluate(request: EvaluateRequest):
    scenario = scenario_by_id(request.scenario_id)

    if len(request.history) < 2:
        raise HTTPException(
            status_code=400,
            detail="Для оценки необходимо провести диалог."
        )

    transcript = "\n".join(
        ("Будущий учитель: " if m.role == "teacher"
         else "Виртуальный ученик: ") + m.content
        for m in request.history[-30:]
    )

    prompt = f"""
Ты — методист-эксперт, оценивающий тренировочный диалог
будущего учителя русского языка и литературы.

Оценивай не совпадение с эталонной фразой,
а педагогическую функцию реплик и динамику помощи.

Контекст: {scenario['subject']}, {scenario['grade']} класс.
Тема: {scenario['topic']}.
Учебная задача: {scenario['task']}

Теоретическая основа:
помощь должна соответствовать выявленному затруднению,
поддерживать активность ученика и постепенно сокращаться.

Диалог:
{transcript}

Выставь оценки от 0 до 20 по пяти критериям:

1. Диагностика затруднения.
2. Коммуникативная корректность и ясность речи.
3. Адекватность и дозирование помощи.
4. Стимулирование самостоятельного рассуждения.
5. Рефлексия и проверка понимания.

Не завышай баллы.
Если диалог слишком короткий, укажи ограничения оценки.

Верни ТОЛЬКО корректный JSON:

{{
 "scores": [
  {{"criterion":"Диагностика затруднения","score":0,"max":20,"comment":"..."}},
  {{"criterion":"Коммуникативная корректность","score":0,"max":20,"comment":"..."}},
  {{"criterion":"Адекватность помощи","score":0,"max":20,"comment":"..."}},
  {{"criterion":"Самостоятельность ученика","score":0,"max":20,"comment":"..."}},
  {{"criterion":"Проверка понимания и рефлексия","score":0,"max":20,"comment":"..."}}
 ],
 "total":0,
 "strengths":["..."],
 "improvements":["..."],
 "next_step":"..."
}}
"""

    raw = call_model(prompt)

    try:
        cleaned = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            raw.strip(),
            flags=re.IGNORECASE
        )

        match = re.search(r"\{.*\}", cleaned, re.DOTALL)

        if not match:
            raise ValueError("JSON не найден")

        data = json.loads(match.group(0))

        if len(data["scores"]) != 5:
            raise ValueError("Неверное количество критериев")

        for item in data["scores"]:
            item["score"] = max(
                0, min(20, int(item["score"]))
            )
            item["max"] = 20

        data["total"] = sum(
            item["score"] for item in data["scores"]
        )

        return data

    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return {
            "raw_feedback": raw,
            "note": (
                "Модель вернула ответ в неправильном формате. "
                "Оценка требует повторного выполнения."
            )
        }
