# перед сохранением выборки проверяем заголовок CSV и каждую строку с заявкой
import csv
import io
import math
import re

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 20000
REQUIRED = {'external_key', 'score'}
OPTIONAL = {'decision', 'actual_default', 'group_label'}
FEATURE = re.compile(r'^feature_[a-z][a-z0-9_]{0,39}$')
KEY = re.compile(r'^[A-Za-z0-9_-]{1,100}$')
GROUP = re.compile(r'^[\w .-]{1,80}$')


# это исключение позволяет обработчику загрузки вернуть пользователю причину отказа в импорте
class ImportErrorCSV(ValueError):
    pass


# распознаём числовые и текстовые обозначения решения или исхода в CSV
def optional_bool(value: str) -> bool | None:
    # пустое поле означает, что решение или исход неизвестен, а ноль обозначает известное значение
    if not value:
        return None
    if value.lower() in {'1', 'true'}:
        return True
    if value.lower() in {'0', 'false'}:
        return False
    raise ValueError('ожидается 0, 1, true, false или пустое значение')


# проверяем числовые поля до передачи прогнозов и признаков в расчёт
def finite_number(value: str) -> float:
    number = float(value)
    # функция float принимает NaN и бесконечность, но для расчёта метрик они недопустимы
    if not math.isfinite(number):
        raise ValueError('число должно быть конечным')
    return number


# разбираем CSV в памяти и при ошибке в заявке указываем номер строки
def parse_csv(content: bytes) -> list[dict]:
    if len(content) > MAX_BYTES:
        raise ImportErrorCSV('Размер CSV превышает 5 МБ')
    try:
        reader = csv.DictReader(io.StringIO(content.decode('utf-8-sig')), strict=True)
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)) or not REQUIRED.issubset(columns):
            raise ImportErrorCSV('Обязательные уникальные столбцы: external_key, score')
        # дополнительные признаки допускаются только в столбцах с именами вида feature_*
        if len(columns) > 25 or any(c not in REQUIRED | OPTIONAL and not FEATURE.fullmatch(c) for c in columns):
            raise ImportErrorCSV('Недопустимые столбцы: используйте только описанную схему')
        features = [c for c in columns if FEATURE.fullmatch(c)]
        rows, keys, groups = [], set(), set()
        # считаем заголовок первой строкой, чтобы номер ошибки совпадал с номером строки в таблице
        for line, row in enumerate(reader, 2):
            if len(rows) >= MAX_ROWS:
                raise ImportErrorCSV('Не более 20 000 строк')
            try:
                # лишние поля DictReader помещает под ключ None, а недостающие заполняет значением None
                if None in row or any(v is None for v in row.values()):
                    raise ValueError('неверное количество полей')
                row = {k: v.strip() for k, v in row.items()}
                key = row['external_key']
                if not KEY.fullmatch(key) or key in keys:
                    raise ValueError('некорректный или повторяющийся external_key')
                # поле score хранит вероятность дефолта, поэтому допустимы только значения от 0 до 1
                score = finite_number(row['score'])
                if not 0 <= score <= 1:
                    raise ValueError('score должен находиться в [0, 1]')
                group = row.get('group_label') or None
                if group and not GROUP.fullmatch(group):
                    raise ValueError('недопустимая категория group_label')
                if group:
                    groups.add(group)
                if len(groups) > 50:
                    raise ValueError('не более 50 групп')
                # пустые признаки пропускаем, чтобы при объяснении модели их можно было отличить от нулевых
                rows.append(dict(external_key=key, score=score,
                                 decision=optional_bool(row.get('decision', '')),
                                 actual_default=optional_bool(row.get('actual_default', '')),
                                 group_label=group,
                                 features={f: finite_number(row[f]) for f in features if row[f]}))
                # запоминаем ключи только в пределах этого файла, чтобы обнаружить повторную загрузку строки
                keys.add(key)
            except ValueError as exc:
                raise ImportErrorCSV(f'Строка {line}: {exc}') from exc
        if not rows:
            raise ImportErrorCSV('Выборка пуста')
        return rows
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ImportErrorCSV('Ожидается корректный CSV в UTF-8 с разделителем запятая') from exc
