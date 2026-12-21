
import os
import json
from pathlib import Path
from typing import List
from functools import lru_cache

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from google import genai
from google.genai import types


# Настройки проекта
BASE_DIR = Path(__file__).resolve().parent
SCENARIO_FILE = BASE_DIR / "scenarios" / "scenarios.json"
STATIC_DIR = BASE_DIR / "static"

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
API_KEY = os.getenv("GEMINI_API_KEY")


# Проверка файлов проекта
if not SCENARIO_FILE.exists():
    raise RuntimeError(f"Не найден файл сценариев: {SCENARIO_FILE}")

if not STATIC_DIR.exists():
    raise RuntimeError(f"Не найдена папка интерфейса: {STATIC_DIR}")


with open(SCENARIO_FILE, "r", encoding="utf-8") as f:
    SCENARIOS = json.load(f)


# Создание приложения
app = FastAPI(
    title="Зона развития — педагогический ИИ-тренажёр"
)

app.mount(
    "/static",
    StaticFiles(directory=str(STATIC_DIR)),
    name="static"
)


# Модели данных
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


# Постоянный Gemini-клиент
@lru_cache(maxsize=1)
def get_client():
    if not API_KEY:
        raise HTTPException(
            status_code=503,
            detail="На сервере не настроен GEMINI_API_KEY."
        )

    try:
        return genai.Client(api_key=API_KEY)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Не удалось создать Gemini-клиент: {str(exc)[:300]}"
        )


# Поиск учебного сценария
def scenario_by_id(scenario_id):
    for scenario in SCENARIOS:
        if scenario["id"] == scenario_id:
            return scenario

    raise HTTPException(
        status_code=404,
        detail="Сценарий не найден"
    )


# Обращение к искусственному интеллекту
def call_model(prompt: str) -> str:
    try:
        client = get_client()

        response = client.models.generate_content(
            model=MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.7
            )
        )

        answer = (response.text or "").strip()

        if not answer:
            raise ValueError("ИИ вернул пустой ответ.")

        return answer

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Ошибка обращения к ИИ: {str(exc)[:400]}"
        )


# Главная страница
@app.get("/")
def home():
    return FileResponse(
        STATIC_DIR / "index.html"
    )


# Список учебных сценариев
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


# Проверка состояния сервера
@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "model": MODEL,
        "api_key_configured": bool(API_KEY)
    }


# Диалог с виртуальным учеником
@app.post("/api/chat")
def chat(request: ChatRequest):

    scenario = scenario_by_id(request.scenario_id)

    transcript = "\n".join(
        (
            "Учитель: "
            if m.role == "teacher"
            else "Ученик: "
        ) + m.content
        for m in request.history[-16:]
    )

    prompt = f"""
Ты играешь ТОЛЬКО роль школьника в педагогической
симуляции для подготовки будущих учителей.

Не выходи из роли ученика, не оценивай учителя,
не раскрывай скрытый профиль и не сообщай
методические подсказки.

Сценарий: {scenario['subject']},
{scenario['grade']} класс.
Тема: {scenario['topic']}

Учебная задача: {scenario['task']}

Скрытый профиль ученика (не раскрывать):
{scenario['student_profile']}

Начальное затруднение:
{scenario['difficulty']}

Правила поведения:

- Отвечай естественно, коротко, возрастным языком
  ученика 12–15 лет.
- Учитывай всю историю диалога и предыдущие
  реплики учителя.
- Не соглашайся автоматически и не выдавай
  правильный ответ сразу.
- Если вопрос учителя слишком сложный или
  непонятный, попроси объяснить иначе.
- Если помощь направляет к рассуждению,
  попробуй рассуждать, иногда ошибаясь.
- Если учитель сообщает готовый ответ, можешь
  повторить его, но не изображай глубокое
  понимание без проверки.
- Не придумывай факты, отсутствующие
  в учебном задании.
- Не делай каждый ответ одинаковым по структуре.

История диалога:
{transcript}

Новая реплика учителя:
{request.teacher_message}

Ответь одной репликой от лица ученика.
Не добавляй заголовок или пояснение.
"""

    answer = call_model(prompt)

    return {
        "student_message": answer
    }


# Педагогическая оценка диалога
@app.post("/api/evaluate")
def evaluate(request: EvaluateRequest):

    scenario = scenario_by_id(request.scenario_id)

    transcript = "\n".join(
        (
            "Будущий учитель: "
            if m.role == "teacher"
            else "Виртуальный ученик: "
        ) + m.content
        for m in request.history[-30:]
    )

    prompt = f"""
Ты — методист-эксперт, оценивающий тренировочный
диалог будущего учителя русского языка и литературы.

Оценивай не совпадение с эталонной фразой,
а педагогическую функцию реплик и динамику помощи.

Контекст: {scenario['subject']},
{scenario['grade']} класс,
тема «{scenario['topic']}».

Учебная задача: {scenario['task']}

Теоретическая основа:
помощь должна соответствовать выявленному
затруднению, поддерживать активность ученика
и по возможности постепенно сокращаться.

Диалог:
{transcript}

Выставь оценки от 0 до 20 по пяти критериям:

1. Диагностика затруднения.
2. Коммуникативная корректность и ясность речи.
3. Адекватность и дозирование помощи.
4. Стимулирование самостоятельного рассуждения.
5. Рефлексия и проверка понимания.

Если в диалоге не проявлено — оцени честно.

Верни ТОЛЬКО корректный JSON следующей структуры:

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

Не завышай баллы.
Если диалог слишком короткий,
укажи ограничения оценки.
"""

    raw = call_model(prompt)

    try:
        cleaned = raw.replace("```json", "").replace("```", "").strip()

        data = json.loads(cleaned)

        data["total"] = sum(
            int(x["score"])
            for x in data["scores"]
        )

        return data

    except Exception:
        return {
            "raw_feedback": raw,
            "note": "Модель вернула ответ не в формате JSON. Оцените результат как предварительный."
        }
