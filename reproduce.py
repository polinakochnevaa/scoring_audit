"""Проверка расчётов разделов 2.1.4 и 2.5.4 пояснительной записки.

Перейдите в корневую папку scoring_audit с подкаталогом data.
Запустите python3 reproduce.py. Из внешних библиотек нужна только NumPy.
Скрипт читает локальные данные, не записывает файлы и не обращается к серверу.
"""
import csv
import json
from pathlib import Path
import numpy as np


def population(seed, n):
    """Формулы из app/analytics/demo.py при нулевом сдвиге."""
    rng = np.random.default_rng(seed)
    groups = rng.choice(['A', 'B'], n)
    debt = np.clip(rng.normal(.45 + .18 * (groups == 'B'), .18, n), 0, 1)
    income = np.clip(rng.normal(.65 - .15 * (groups == 'B'), .2, n), 0, 1)
    history = rng.uniform(0, 1, n)
    logit = -1.0 + 3.8 * debt - 2.4 * income - 1.8 * history
    y = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    return np.column_stack([debt, income, history]), y, groups


def discrepancy(approved, default, group_a):
    gaps = []
    for mask in [default >= 0, default == 0, default == 1]:
        gaps.append(abs(approved[group_a & mask].mean() - approved[~group_a & mask].mean()))
    return gaps[0], max(gaps[1:])


def metrics(approved, default, group):
    dp, eo = discrepancy(approved, default, group == 'A')
    denial = np.sum(~approved & (default == 0))
    approval = np.sum(approved & (default == 1))
    print(f'{approved.sum():5d} {denial:6d} {approval:6d} {dp:8.4f} {eo:8.4f}'
          f' {100 * denial / (default == 0).sum():7.2f} {100 * approval / (default == 1).sum():7.2f}')
    return int(denial), int(approval)


def check_limits(v1, v2, y, groups):
    """Проверка пределов при неизменном распределении и случайных метках."""
    approved = v2 <= .50
    rng = np.random.default_rng(42)
    values = [discrepancy(approved, y, rng.permutation(groups) == 'A') for _ in range(10000)]
    print('95-е процентили DP и EO', np.quantile(values, .95, axis=0))
    counts = np.histogram(v1, bins=np.linspace(0, 1, 11))[0]
    rng = np.random.default_rng(42)
    paired = rng.multinomial(len(y), counts / len(y), size=(10000, 2)) + .5
    p, q = (paired / paired.sum(axis=2, keepdims=True)).transpose(1, 0, 2)
    psi = ((q - p) * np.log(q / p)).sum(axis=1)
    print('99-й процентиль PSI', np.quantile(psi, .99))
    assert len(np.unique(v2)) == len(y)
    ordered = y[np.argsort(v2)]
    fa = np.r_[0, np.cumsum(ordered)]
    fn = (1 - y).sum() - np.r_[0, np.cumsum(1 - ordered)]
    print('Минимум ложных отказов при доле ошибочных одобрений не выше 40 %',
          fn[fa <= .4 * y.sum()].min())


def main():
    data = Path(__file__).resolve().parent / 'data'
    if not (data / 'model_v2.json').is_file():
        raise SystemExit('Рядом со скриптом нужен каталог data из проекта scoring_audit.')
    models = [json.loads((data / f'model_v{i}.json').read_text(encoding='utf-8')) for i in [1, 2]]
    for seed in [42, 43]:
        x, y, group = population(seed, 800)
        scores = [1 / (1 + np.exp(-(x @ m['coef'] + m['intercept']))) for m in models]
        if seed == 42:
            for i, score in enumerate(scores, 1):
                with (data / f'demo_v{i}.csv').open(encoding='utf-8-sig') as file:
                    rows = list(csv.DictReader(file))
                assert np.allclose(x, [[float(r[k]) for k in models[i-1]['features']] for r in rows])
                assert np.allclose(score, [float(r['score']) for r in rows], atol=1e-10, rtol=0)
                assert np.array_equal(group, [r['group_label'] for r in rows])
                assert np.array_equal(y, [int(r['actual_default']) for r in rows])
            check_limits(*scores, y, group)
        print(f'Выборка {seed}. Погашений {len(y)-y.sum()}, дефолтов {y.sum()}')
        print('ЛО — ложные отказы среди погашений. ОО — ошибочные одобрения среди дефолтов.')
        print('Вариант          Одобрено  ЛО     ОО       DP       EO    ЛО,%    ОО,%')
        print('v1, порог 0.50    ', end='')
        metrics(scores[0] <= .50, y, group)
        results = {}
        for threshold in range(50, 76, 5):
            print(f'v2, порог {threshold/100:.2f}    ', end='')
            results[threshold] = metrics(scores[1] <= threshold / 100, y, group)
        coef = np.array(models[1]['coef'], dtype=float)
        coef[0] = (models[0]['coef'][0] + coef[0]) / 2
        print(f'Коэф. {coef[0]:.4f}, 0.50 ', end='')
        adjusted = metrics((x @ coef + models[1]['intercept']) <= 0, y, group)
        for label, (denial, approval) in [('Порог 0.70', results[70]), ('Средний коэффициент', adjusted)]:
            saved = results[50][0] - denial
            extra = approval - results[50][1]
            print(f'{label}. Снижение ЛО на {saved}, рост ОО на {extra}.')
        if seed == 42:
            ratio = (results[50][0] - adjusted[0]) / (adjusted[1] - results[50][1])
            print(f'Средний коэффициент. Отношение стоимостей ошибок при равных потерях: {ratio:.2f}')


if __name__ == '__main__':
    main()
