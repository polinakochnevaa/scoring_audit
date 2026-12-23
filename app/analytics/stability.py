# сравниваем показатели текущей проверки с базовой и оцениваем сдвиг распределения прогнозов
import numpy as np


# индекс PSI показывает, насколько изменилось распределение прогнозов по интервалам
def population_stability_index(previous: list[int], current: list[int]) -> float:
    # сглаживание 0,5 наблюдения в каждой корзине исключает деление на ноль
    p = np.asarray(previous, dtype=float) + .5
    q = np.asarray(current, dtype=float) + .5
    # переход от числа заявок к долям позволяет сравнить выборки разного объёма
    p, q = p / p.sum(), q / q.sum()
    return float(np.sum((q-p)*np.log(q/p)))


# для расчёта разностей выбираем числовые показатели и исключаем матрицу ошибок
def comparable_metrics(result: dict) -> dict:
    return {'mean_score': result['mean_score'], 'approval_rate': result['approval_rate'],
            **{k: v for k, v in result['quality'].items() if k != 'confusion'}, **result['fairness']}


# сопоставляем текущий результат с базой и отмечаем ограничения такого сравнения
def compare(result: dict, baseline: dict | None) -> tuple[dict, list[str]]:
    if not baseline:
        return {}, ['Устойчивость не оценена: не выбрана базовая проверка.']
    warnings = []
    current, previous = comparable_metrics(result), comparable_metrics(baseline)
    current_groups = {g['group'] for g in result['groups']}
    previous_groups = {g['group'] for g in baseline['groups']}
    current_eligible = {g['group'] for g in result['groups'] if g['eligible']}
    previous_eligible = {g['group'] for g in baseline['groups'] if g['eligible']}
    # для сравнения DP и EO должны совпадать и все группы, и группы, прошедшие отбор по размеру
    groups_match = current_groups == previous_groups and current_eligible == previous_eligible
    if not groups_match:
        warnings.append('Состав групп или допустимых к сравнению групп различается: межгрупповой дрейф не рассчитан; остальные изменения описательные.')
    for name in ('outcomes', 'decisions', 'joint', 'groups'):
        if abs(result['coverage'][name]/result['n'] - baseline['coverage'][name]/baseline['n']) > .10:
            warnings.append(f'Покрытие поля {name} различается более чем на 10 п. п.; сравнение может отражать изменение состава данных.')
    values = {}
    for name, value in current.items():
        old = previous.get(name)
        comparable = groups_match or name not in result['fairness']
        # положительная разность означает рост показателя относительно базы
        delta = value - old if comparable and value is not None and old is not None else None
        values[name] = {'previous': old, 'current': value, 'delta': delta}
    # для PSI границы интервалов обеих гистограмм должны совпадать
    if baseline.get('histogram', {}).get('labels') == result['histogram']['labels']:
        psi = population_stability_index(baseline['histogram']['counts'], result['histogram']['counts'])
        values['psi'] = {'previous': None, 'current': psi, 'delta': None}
    return values, warnings
