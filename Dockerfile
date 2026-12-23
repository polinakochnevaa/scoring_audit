FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# отдельный слой с зависимостями можно повторно использовать при правках кода
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home appuser
COPY app ./app
# запускаем сервер от имени обычного пользователя контейнера
USER appuser
EXPOSE 8000
# внутри контейнера Uvicorn принимает запросы на порту 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
