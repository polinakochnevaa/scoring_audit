# Архитектура и интерфейсы

## Компоненты

```mermaid
flowchart LR
    Browser[Браузер HTML / CSS / JS] --> API[FastAPI REST API]
    API --> Security[Сессии и RBAC]
    API --> Services[Сервисный слой]
    Services --> Import[Валидация CSV]
    Services --> Analytics[Аналитическое ядро]
    Analytics --> Quality[sklearn / Pandas / NumPy]
    Analytics --> Fairness[Fairlearn / формулы]
    Analytics --> Explain[SHAP]
    Services --> ORM[SQLAlchemy]
    ORM --> DB[(PostgreSQL / SQLite)]
    API --> Reports[Jinja2 / Plotly / HTML]
```

## ER-диаграмма

```mermaid
erDiagram
    users ||--o{ models : creates
    users ||--o{ datasets : uploads
    users ||--o{ audits : initiates
    users ||--o{ action_logs : acts
    users ||--o{ login_sessions : authenticates
    models ||--o{ datasets : contains
    models ||--o{ audits : evaluated
    datasets ||--o{ applications : includes
    datasets ||--o{ audits : analyzed
    audits o|--o{ audits : baseline
    audits ||--o{ metrics : yields
    audits ||--o{ findings : detects
    audits ||--o{ reports : exports
```

Все восемь таблиц из плана сохранены. Расширения: `action_logs`, `login_sessions`; JSON `artifact`, `features`, `settings`, `result`; поля заключения, базовой проверки и названия. `reports.html` хранит снимок отчета, `file_path` — путь его API-выгрузки. Метрики и замечания сохраняются в реляционных таблицах; JSON результата сохраняет целостный снимок, включая матрицу ошибок, покрытие, гистограмму, настройки сравнения и SHAP. В основной БД идентификаторы BIGINT, для SQLite используется INTEGER. Для метрик и score выбран Float вместо DECIMAL из плана, поскольку sklearn/NumPy вычисляют величины с плавающей точкой и это не денежные суммы. Все отчеты форматируют численные результаты до разумной точности.

## REST API

| Метод | Путь | Назначение |
|---|---|---|
| POST | `/api/login` | вход |
| POST | `/api/logout` | выход и отзыв текущей сессии |
| GET | `/api/me` | текущий пользователь |
| GET, POST | `/api/users` | список/создание пользователей |
| GET, PATCH, DELETE | `/api/users/{id}` | просмотр, изменение, деактивация |
| GET, POST | `/api/models` | реестр/регистрация версии |
| GET, PATCH, DELETE | `/api/models/{id}` | просмотр, описание, удаление |
| GET, POST | `/api/datasets` | список/загрузка multipart CSV |
| GET, PATCH, DELETE | `/api/datasets/{id}` | просмотр, имя, удаление |
| GET | `/api/datasets/{id}/groups` | известные группы |
| GET, POST | `/api/audits` | история/запуск проверки |
| GET, PATCH, DELETE | `/api/audits/{id}` | результат, заключение, удаление |
| POST | `/api/audits/{id}/reports` | формирование снимка HTML |
| GET | `/api/reports` | реестр отчетов |
| GET, PATCH, DELETE | `/api/reports/{id}` | просмотр, переименование с пересборкой, удаление |
| GET | `/api/reports/{id}/download` | скачивание HTML |
| GET | `/api/logs` | журнал (admin) |

Код 401 — нет действующей сессии, 403 — недостаточно прав или нет защитного заголовка, 404 — запись не найдена, 409 — конфликт уникальности/связей, 422 — ошибка входных данных. Пользователи, на которых ссылаются проверки, деактивируются вместо физического удаления. Удаление связанных проверок/моделей ограничивается внешними ключами; строки заявки, метрики, findings и отчеты каскадно удаляются вместе с соответствующей родительской записью.

### Пример API (macOS/Linux)

```bash
curl -c cookies.txt -H 'Content-Type: application/json' \
  -H 'X-Requested-With: ScoringAudit' \
  -d '{"email":"analyst@demo.local","password":"DemoAudit2026!"}' \
  http://localhost:8000/api/login
curl -b cookies.txt http://localhost:8000/api/datasets
```

Используйте фактический ID выборки из ответа. Для создания аудита:

```bash
curl -b cookies.txt -H 'Content-Type: application/json' \
  -H 'X-Requested-With: ScoringAudit' \
  -d '{"title":"Контроль","dataset_id":1,"threshold":0.5}' \
  http://localhost:8000/api/audits
```

После тестирования удалите файл cookies.txt. Контракты доступны в `/docs`.

## Безопасность и границы

Argon2id хеширует пароли, случайные сессионные токены хранятся в БД в форме SHA-256, cookie HttpOnly/SameSite Strict, срок жизни — 8 часов. Для POST/PATCH/DELETE требуется специальный заголовок (межсайтовые обычные формы его не отправляют, CORS не включен). Роль и активность проверяются на сервере при каждом запросе, а не только через скрытие элементов интерфейса. HTML-поля экранируются. ORM параметризует запросы. `COOKIE_SECURE=1` предназначено для HTTPS; локальный HTTP требует значения 0 или отсутствия переменной. Учетные записи и данные — локальная демонстрация. Смена пароля отзывает все сессии учетной записи. Сессии с истекшим сроком не очищаются автоматически; для эксплуатации требуется плановая очистка и защита от перебора паролей.
