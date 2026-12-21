
# Зона развития

ИИ-тренажёр для подготовки будущих учителей русского языка и литературы к педагогическому сопровождению обучающихся 7–9 классов.

## Запуск локально
1. Установить Python 3.11 или новее.
2. Создать виртуальное окружение и установить зависимости: `pip install -r requirements.txt`.
3. Установить переменную окружения `GEMINI_API_KEY`.
4. Запустить: `uvicorn main:app --reload`.
5. Открыть `http://127.0.0.1:8000`.

## Развёртывание на Render
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- В Environment добавить `GEMINI_API_KEY` и при необходимости `GEMINI_MODEL`.

Не публикуйте API-ключ в GitHub и не передавайте его в клиентский JavaScript.
