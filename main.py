
import os
import json
from pathlib import Path
from contextlib import asynccontextmanager
from typing import List

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from google import genai
from google.genai import types


# =========================
# НАСТРОЙКИ
# =========================

BASE_DIR = Path(__file__).resolve().parent
SCENARIO_FILE = BASE_DIR / "scenarios" / "scenarios.json"

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
API_KEY = os.getenv("GEMINI_API_KEY")

MAX_HISTORY_CHAT = 12
MAX_HISTORY_EVALUATE = 24


# =========================
# ЗАГРУЗКА СЦЕНАРИЕВ
# =========================

with open(SCENARIO_FILE, "r", encoding="utf-8") as f:
    SCENARIOS = json.load(f)


# =========================
# ЖИЗНЕННЫЙ ЦИКЛ GEMINI
# =========================

@asynccontextmanager
async def lifespan(app: FastAPI):

    app.state.gemini_client = None

    if API_KEY:
        app.state.gemini_client = genai.Client(
            api_key=API_KEY,
            http_options=types.HttpOptions(
                timeout=90000,
                retry_options=types.HttpRetryOptions(
                    initial_delay=1.0,
                    attempts=4,
                    exp_base=2.0,
                    max_delay=12.0,
                    jitter=1.0,
                    http_status_codes=[
                        408,
                        429,
                        500,
                        502,
                        503,
                        504
                    ]
                )
            )
        )

    yield

    client = app.state.gemini_client

    if client is not None:
        client.close()


app = FastAPI(
    title="Зона развития — педагогический ИИ-тренажёр",
    lifespan=lifespan
)


# =========================
# СТАТИЧЕСКИЕ ФАЙЛЫ
# =========================

app.mount(
    "/static",
    StaticFiles(directory=BASE_DIR / "static"),
    name="static"
)


# =========================
# МОДЕЛИ ДАННЫХ
# =========================

class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    scenario_id: str
    history: List[ChatMessage] = Field(default_factory=list)
    teacher_message: str = Field(
        min_length=1,
        max_length=2000
    )


class EvaluateRequest(BaseModel):
    scenario_id: str
    history: List[ChatMessage]


# =========================
# СЦЕНАРИИ
# =========================

def scenario_by_id(scenario_id):

    for scenario in SCENARIOS:
        if scenario["id"] == scenario_id:
            return scenario

    raise HTTPException(
        status_code=404,
        detail="Сценарий не найден."
    )


# =========================
# ОБРАЩЕНИЕ К GEMINI
# =========================

def call_model(
    prompt: str,
    client,
    max_tokens: int = 400,
    json_mode: bool = False
) -> str:

    if client is None:
        raise HTTPException(
            status_code=503,
            detail="Gemini API не настроен. Проверьте GEMINI_API_KEY в Render."
        )

    config = types.GenerateContentConfig(
        temperature=0.5,
        max_output_tokens=max_tokens,
        response_mime_type=(
            "application/json" if json_mode else "text/plain"
        )
    )

    try:

        response = client.models.generate_content(
            model=MODEL,
            contents=prompt,
            config=config
        )

        answer = (response.text or "").strip()

        if not answer:
            raise HTTPException(
                status_code=502,
                detail="ИИ вернул пустой ответ. Попробуйте ещё раз."
            )

        return answer

    except HTTPException:
        raise

    except Exception as exc:

        error = str(exc)
        error_lower = error.lower()

        print(f"GEMINI ERROR: {error[:1000]}")

        if "429" in error or "resource_exhausted" in error_lower:
            raise HTTPException(
                status_code=429,
                detail="Превышен лимит запросов Gemini. Попробуйте позже."
            )

        if "503" in error or "unavailable" in error_lower:
            raise HTTPException(
                status_code=503,
                detail="Gemini временно перегружен. Попробуйте повторить запрос."
            )

        if "504" in error or "deadline" in error_lower:
            raise HTTPException(
                status_code=504,
                detail="ИИ не успел обработать запрос. Попробуйте ещё раз."
            )

        raise HTTPException(
            status_code=502,
            detail=f"Ошибка обращения к ИИ: {error[:300]}"
        )


# =========================
# ГЛАВНАЯ СТРАНИЦА
# =========================

@app.get("/")
def home():

    return FileResponse(
        BASE_DIR / "static" / "index.html"
    )


# =========================
# СПИСОК СЦЕНАРИЕВ
# =========================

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


# =========================
# ПРОВЕРКА СЕРВЕРА
# =========================

@app.get("/api/health")
def health(request: Request):

    client = request.app.state.gemini_client

    return {
        "status": "ok",
        "model": MODEL,
        "api_key_configured": bool(API_KEY),
        "gemini_client_ready": client is not None
    }


# =========================
# ПЕДАГОГИЧЕСКИЙ ДИАЛОГ
# =========================

@app.post("/api/chat")
def chat(
    request: ChatRequest,
    http_request: Request
):

    scenario = scenario_by_id(request.scenario_id)

    client = http_request.app.state.gemini_client

    history = request.history[-MAX_HISTORY_CHAT:]

    transcript = "\n".join(
        (
            "Учитель: "
            if m.role == "teacher"
            else "Ученик: "
        ) + m.content[:1500]
        for m in history
    )

    prompt = f"""
Ты играешь ТОЛЬКО роль школьника в педагогической
симуляции для подготовки будущих учителей.

Не выходи из роли ученика.
Не оценивай учителя.
Не раскрывай скрытый профиль ученика.
Не сообщай методические подсказки.

СЦЕНАРИЙ:
Предмет: {scenario['subject']}
Класс: {scenario['grade']}
Тема: {scenario['topic']}

Учебная задача:
{scenario['task']}

Скрытый профиль ученика:
{scenario['student_profile']}

Начальное затруднение:
{scenario['difficulty']}

ПРАВИЛА ПОВЕДЕНИЯ:

1. Отвечай естественно, коротко, языком ученика 12–15 лет.
2. Учитывай историю диалога.
3. Не соглашайся автоматически с учителем.
4. Не выдавай правильный ответ сразу.
5. Если объяснение непонятно, попроси объяснить иначе.
6. Если учитель задаёт наводящий вопрос, попробуй рассуждать.
7. Иногда допускай ошибки, соответствующие уровню ученика.
8. Если учитель сообщает готовый ответ, не изображай
   глубокое понимание без проверки.
9. Не придумывай факты, отсутствующие в задании.
10. Сохраняй естественную индивидуальность ученика.

ИСТОРИЯ ДИАЛОГА:
{transcript}

НОВАЯ РЕПЛИКА УЧИТЕЛЯ:
{request.teacher_message}

Ответь одной короткой репликой от лица ученика.
Не добавляй заголовки и пояснения.
"""

    answer = call_model(
        prompt=prompt,
        client=client,
        max_tokens=250
    )

    return {
        "student_message": answer
    }


# =========================
# АНАЛИЗ ПЕДАГОГИЧЕСКОГО ДИАЛОГА
# =========================

@app.post("/api/evaluate")
def evaluate(
    request: EvaluateRequest,
    http_request: Request
):

    scenario = scenario_by_id(request.scenario_id)

    client = http_request.app.state.gemini_client

    if len(request.history) < 2:
        raise HTTPException(
            status_code=400,
            detail="Для анализа необходимо провести хотя бы один обмен репликами."
        )

    history = request.history[-MAX_HISTORY_EVALUATE:]

    transcript = "\n".join(
        (
            "Будущий учитель: "
            if m.role == "teacher"
            else "Виртуальный ученик: "
        ) + m.content[:1500]
        for m in history
    )

    prompt = f"""
Ты — методист-эксперт, оценивающий тренировочный
диалог будущего учителя русского языка и литературы.

ОЦЕНИВАЙ:
- педагогическую функцию реплик;
- умение выявлять затруднения;
- качество обратной связи;
- динамику оказания помощи;
- самостоятельность ученика.

Не оценивай совпадение с эталонными фразами.

КОНТЕКСТ:
Предмет: {scenario['subject']}
Класс: {scenario['grade']}
Тема: {scenario['topic']}

Учебная задача:
{scenario['task']}

Теоретическая основа:
Помощь должна соответствовать выявленному затруднению,
поддерживать активность ученика и постепенно сокращаться.

ДИАЛОГ:
{transcript}

ОЦЕНИ ДИАЛОГ ПО ПЯТИ КРИТЕРИЯМ.
Каждый критерий оценивается от 0 до 20 баллов.

1. Диагностика затруднения.
2. Коммуникативная корректность и ясность речи.
3. Адекватность и дозирование помощи.
4. Стимулирование самостоятельного рассуждения.
5. Проверка понимания и рефлексия.

ВАЖНЫЕ ПРАВИЛА:
- Не завышай оценки.
- Обосновывай каждую оценку конкретными репликами.
- Не приписывай учителю действия, которых он не совершал.
- Если диалог короткий, учитывай ограниченность материала.
- Не считай грубость допустимой педагогической стратегией.
- Проверяй, действительно ли ученик понял материал.

ВЕРНИ ТОЛЬКО JSON СЛЕДУЮЩЕЙ СТРУКТУРЫ:

{{
  "scores": [
    {{
      "criterion": "Диагностика затруднения",
      "score": 0,
      "max": 20,
      "comment": "..."
    }},
    {{
      "criterion": "Коммуникативная корректность",
      "score": 0,
      "max": 20,
      "comment": "..."
    }},
    {{
      "criterion": "Адекватность помощи",
      "score": 0,
      "max": 20,
      "comment": "..."
    }},
    {{
      "criterion": "Самостоятельность ученика",
      "score": 0,
      "max": 20,
      "comment": "..."
    }},
    {{
      "criterion": "Проверка понимания и рефлексия",
      "score": 0,
      "max": 20,
      "comment": "..."
    }}
  ],
  "total": 0,
  "strengths": ["..."],
  "improvements": ["..."],
  "next_step": "..."
}}

Сумма баллов должна соответствовать сумме пяти критериев.
"""

    raw = call_model(
        prompt=prompt,
        client=client,
        max_tokens=1200,
        json_mode=True
    )

    try:

        cleaned = raw.strip()

        if cleaned.startswith("```"):
            cleaned = cleaned.replace("```json", "")
            cleaned = cleaned.replace("```", "")
            cleaned = cleaned.strip()

        data = json.loads(cleaned)

        if not isinstance(data.get("scores"), list):
            raise ValueError("Некорректная структура оценок")

        if len(data["scores"]) != 5:
            raise ValueError("Ожидалось пять критериев")

        total = 0

        for item in data["scores"]:

            score = int(item["score"])

            if not 0 <= score <= 20:
                raise ValueError("Недопустимая оценка")

            item["score"] = score
            item["max"] = 20

            total += score

        data["total"] = total

        return data

    except Exception as exc:

        print(f"EVALUATION JSON ERROR: {exc}")
        print(f"RAW RESPONSE: {raw[:1500]}")

        raise HTTPException(
            status_code=502,
            detail="Не удалось корректно обработать анализ. Повторите оценивание."
        )
