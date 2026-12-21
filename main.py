
import os
import json
import re
from pathlib import Path
from typing import List
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = Path(__file__).resolve().parent
SCENARIO_FILE = BASE_DIR / "scenarios" / "scenarios.json"

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

FALLBACK_MODELS = [
    x.strip()
    for x in os.getenv(
        "GEMINI_FALLBACK_MODELS",
        "gemini-3.5-flash,gemini-3.5-flash-lite"
    ).split(",")
    if x.strip()
]

API_KEY = os.getenv("GEMINI_API_KEY")

app = FastAPI(title="Зона развития — педагогический ИИ-тренажёр")

with open(SCENARIO_FILE, "r", encoding="utf-8") as f:
    SCENARIOS = json.load(f)

app.mount(
    "/static",
    StaticFiles(directory=BASE_DIR / "static"),
    name="static"
)

_client = None


# =====================================================
# DATA MODELS
# =====================================================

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


# =====================================================
# GEMINI CLIENT
# =====================================================

def get_client():
    global _client

    if not API_KEY:
        raise HTTPException(
            status_code=503,
            detail="GEMINI_API_KEY не настроен на сервере."
        )

    if _client is None:
        _client = genai.Client(
            api_key=API_KEY,
            http_options=types.HttpOptions(
                timeout=90000,
                retry_options=types.HttpRetryOptions(
                    initial_delay=1.0,
                    attempts=3,
                    max_delay=8.0,
                    http_status_codes=[
                        408, 429, 500, 502, 503, 504, 529
                    ]
                )
            )
        )

    return _client


def is_temporary_error(exc):
    message = str(exc).lower()

    code = getattr(exc, "code", None)
    if code is None:
        code = getattr(exc, "status_code", None)

    if code in (408, 429, 500, 502, 503, 504, 529):
        return True

    temporary_markers = [
        "503",
        "429",
        "500",
        "502",
        "504",
        "529",
        "unavailable",
        "overloaded",
        "high demand",
        "resource_exhausted",
        "timeout",
        "timed out",
        "connection reset"
    ]

    return any(marker in message for marker in temporary_markers)


def call_model(prompt: str, task="chat") -> str:
    client = get_client()

    models = list(dict.fromkeys([MODEL] + FALLBACK_MODELS))
    errors = []

    if task == "evaluate":
        generation_config = types.GenerateContentConfig(
            temperature=0.2,
            max_output_tokens=1800,
            response_mime_type="application/json"
        )
    else:
        generation_config = types.GenerateContentConfig(
            temperature=0.7,
            max_output_tokens=250
        )

    for model_name in models:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=generation_config
            )

            answer = (response.text or "").strip()

            if answer:
                return answer

            errors.append(f"{model_name}: пустой ответ")

        except Exception as exc:
            errors.append(f"{model_name}: {str(exc)[:200]}")

            if not is_temporary_error(exc):
                break

    error_details = " | ".join(errors)

    raise HTTPException(
        status_code=503,
        detail=(
            "ИИ временно недоступен. "
            "Попробуйте отправить запрос ещё раз. "
            f"Подробности: {error_details[:500]}"
        )
    )


# =====================================================
# SCENARIOS
# =====================================================

def scenario_by_id(scenario_id):
    for scenario in SCENARIOS:
        if scenario["id"] == scenario_id:
            return scenario

    raise HTTPException(
        status_code=404,
        detail="Сценарий не найден."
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
        "fallback_models": FALLBACK_MODELS,
        "api_key_configured": bool(API_KEY),
        "gemini_client_initialized": _client is not None
    }


# =====================================================
# STUDENT DIALOGUE
# =====================================================

@app.post("/api/chat")
def chat(request: ChatRequest):

    scenario = scenario_by_id(request.scenario_id)

    transcript = "\n".join(
        (
            "Учитель: "
            if m.role == "teacher"
            else "Ученик: "
        ) + m.content
        for m in request.history[-20:]
    )

    prompt = f"""
Ты играешь исключительно роль школьника в педагогической
симуляции для подготовки будущих учителей.

ТВОЯ РОЛЬ:
Ты ученик, а не методист и не преподаватель.
Не выходи из роли, не раскрывай скрытый профиль
и не сообщай учителю методические подсказки.

КОНТЕКСТ:
Предмет: {scenario['subject']}
Класс: {scenario['grade']}
Тема: {scenario['topic']}
Учебная задача: {scenario['task']}

Скрытый профиль ученика:
{scenario['student_profile']}

Начальное затруднение:
{scenario['difficulty']}

ПРАВИЛА ДИАЛОГА:

1. Отвечай естественно, коротко, языком ученика 12–15 лет.
2. Учитывай всю историю разговора.
3. Не соглашайся автоматически со всем, что говорит учитель.
4. Не выдавай правильный ответ сразу.
5. Если объяснение непонятно, попроси объяснить иначе.
6. Если учитель помогает рассуждать, постепенно пробуй
   самостоятельно находить ответ.
7. Иногда допускай естественные ошибки и сомнения.
8. Если учитель грубит, реагируй соответственно ситуации.
9. Не повторяй одинаковые конструкции в каждом ответе.
10. Не придумывай факты, отсутствующие в задании.

ИСТОРИЯ ДИАЛОГА:
{transcript}

НОВАЯ РЕПЛИКА УЧИТЕЛЯ:
{request.teacher_message}

Ответь одной естественной репликой от лица ученика.
Не добавляй заголовки и пояснения.
"""

    answer = call_model(prompt, task="chat")

    return {
        "student_message": answer
    }


# =====================================================
# DIALOGUE EVALUATION
# =====================================================

@app.post("/api/evaluate")
def evaluate(request: EvaluateRequest):

    scenario = scenario_by_id(request.scenario_id)

    transcript = "\n".join(
        (
            "Будущий учитель: "
            if m.role == "teacher"
            else "Виртуальный ученик: "
        ) + m.content
        for m in request.history[-40:]
    )

    if not transcript.strip():
        raise HTTPException(
            status_code=400,
            detail="Диалог пуст. Сначала проведите тренировку."
        )

    prompt = f"""
Ты — опытный методист и эксперт по педагогической риторике.

Твоя задача — профессионально проанализировать диалог
будущего учителя с виртуальным учеником.

КОНТЕКСТ:
Предмет: {scenario['subject']}
Класс: {scenario['grade']}
Тема: {scenario['topic']}
Учебная задача: {scenario['task']}

ТЕОРЕТИЧЕСКАЯ ОСНОВА:

Эффективная педагогическая помощь должна:
- соответствовать реальному затруднению ученика;
- учитывать его уровень понимания;
- поддерживать самостоятельное мышление;
- использовать понятную и корректную речь;
- постепенно сокращаться по мере освоения материала;
- завершаться проверкой понимания.

ДИАЛОГ:
{transcript}

ЗАДАНИЕ:

Оцени действия учителя по пяти критериям.

Каждый критерий оценивается от 0 до 20 баллов.

1. Диагностика затруднения.
Определил ли учитель, что именно ученик не понимает?
Задавал ли уточняющие вопросы?

2. Коммуникативная корректность и ясность речи.
Насколько понятно, уважительно и грамотно общался учитель?
Учитывай грубость, давление, неуместные выражения.

3. Адекватность и дозирование помощи.
Соответствовала ли помощь затруднению?
Не давал ли учитель готовый ответ слишком рано?

4. Стимулирование самостоятельного рассуждения.
Побуждал ли учитель ученика думать, анализировать,
сравнивать и самостоятельно находить решение?

5. Проверка понимания и рефлексия.
Проверил ли учитель, действительно ли ученик понял материал?
Предложил ли самостоятельно объяснить или применить знание?

ПРАВИЛА ОЦЕНИВАНИЯ:

- Не завышай оценки.
- Не оценивай только количество реплик.
- Анализируй содержание каждой реплики учителя.
- Учитывай реакцию виртуального ученика.
- Не путай активность учителя с эффективностью его помощи.
- Если учитель оскорбляет ученика, снижай оценку
  коммуникативной корректности.
- Если диалог короткий, укажи ограничения оценки.
- Комментарии должны содержать конкретные примеры
  из диалога.
- Не придумывай действий, которых не было.

ВЕРНИ ТОЛЬКО JSON СТРОГО СЛЕДУЮЩЕЙ СТРУКТУРЫ:

{{
  "scores": [
    {{
      "criterion": "Диагностика затруднения",
      "score": 0,
      "max": 20,
      "comment": "Конкретный анализ"
    }},
    {{
      "criterion": "Коммуникативная корректность",
      "score": 0,
      "max": 20,
      "comment": "Конкретный анализ"
    }},
    {{
      "criterion": "Адекватность помощи",
      "score": 0,
      "max": 20,
      "comment": "Конкретный анализ"
    }},
    {{
      "criterion": "Самостоятельность ученика",
      "score": 0,
      "max": 20,
      "comment": "Конкретный анализ"
    }},
    {{
      "criterion": "Проверка понимания и рефлексия",
      "score": 0,
      "max": 20,
      "comment": "Конкретный анализ"
    }}
  ],
  "total": 0,
  "strengths": [
    "Сильная сторона"
  ],
  "improvements": [
    "Что необходимо улучшить"
  ],
  "next_step": "Конкретная рекомендация"
}}
"""

    raw = call_model(prompt, task="evaluate")

    try:
        cleaned = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            raw.strip(),
            flags=re.IGNORECASE
        )

        start = cleaned.find("{")

        if start == -1:
            raise ValueError("JSON не найден")

        data, _ = json.JSONDecoder().raw_decode(cleaned[start:])

        scores = data.get("scores", [])

        if len(scores) != 5:
            raise ValueError("Неверное количество критериев")

        total = 0

        for item in scores:
            score = max(0, min(20, int(item["score"])))
            item["score"] = score
            item["max"] = 20
            total += score

        data["total"] = total

        return data

    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                "Не удалось обработать результат оценки. "
                "Попробуйте повторить анализ. "
                f"Причина: {str(exc)[:200]}"
            )
        )
