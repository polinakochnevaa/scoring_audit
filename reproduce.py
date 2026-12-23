# скрипт воспроизводит расчёты из разделов 2.1.4 и 2.5.4 пояснительной записки
# запуск из папки проекта командой python3 reproduce.py требует только библиотеки NumPy
import csv
import json
from pathlib import Path
import numpy as np


# восстанавливаем синтетические заявки по тому же алгоритму, что и в приложении
def population(seed, n):
    # повторяем формулы из app/analytics/demo.py без сдвига долговой нагрузки
    rng = np.random.default_rng(seed)
    groups = rng.choice(['A', 'B'], n)
    debt = np.clip(rng.normal(.45 + .18 * (groups == 'B'), .18, n), 0, 1)
    income = np.clip(rng.normal(.65 - .15 * (groups == 'B'), .2, n), 0, 1)
    history = rng.uniform(0, 1, n)
    logit = -1.0 + 3.8 * debt - 2.4 * income - 1.8 * history
    y = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    return np.column_stack([debt, income, history]), y, groups


# по долям одобрений в группах A и B независимо вычисляем разрывы DP и EO
def discrepancy(approved, default, group_a):
    gaps = []
    # сначала сравниваем все решения для DP, затем отдельно погашения и дефолты для EO
    for mask in [default >= 0, default == 0, default == 1]:
        gaps.append(abs(approved[group_a & mask].mean() - approved[~group_a & mask].mean()))
    return gaps[0], max(gaps[1:])


# печатаем показатели сценария и возвращаем числа ошибок для сравнения вариантов
def metrics(approved, default, group):
    dp, eo = discrepancy(approved, default, group == 'A')
    denial = np.sum(~approved & (default == 0))
    approval = np.sum(approved & (default == 1))
    print(f'{approved.sum():5d} {denial:6d} {approval:6d} {dp:8.4f} {eo:8.4f}'
          f' {100 * denial / (default == 0).sum():7.2f} {100 * approval / (default == 1).sum():7.2f}')
    return int(denial), int(approval)


# проверяем пороги риска и ищем минимум ложных отказов при ограничении ошибочных одобрений
def check_limits(v1, v2, y, groups):
    # оцениваем разброс метрик при случайном составе групп и неизменном распределении прогнозов
    approved = v2 <= .50
    rng = np.random.default_rng(42)
    # перемешиваем только метки групп 10 000 раз, сохраняя решения, исходы и размеры групп
    values = [discrepancy(approved, y, rng.permutation(groups) == 'A') for _ in range(10000)]
    print('95-е процентили DP и EO', np.quantile(values, .95, axis=0))
    counts = np.histogram(v1, bins=np.linspace(0, 1, 11))[0]
    rng = np.random.default_rng(42)
    # для оценки случайных колебаний PSI строим пары выборок из одного распределения v1
    paired = rng.multinomial(len(y), counts / len(y), size=(10000, 2)) + .5
    p, q = (paired / paired.sum(axis=2, keepdims=True)).transpose(1, 0, 2)
    psi = ((q - p) * np.log(q / p)).sum(axis=1)
    print('99-й процентиль PSI', np.quantile(psi, .99))
    assert len(np.unique(v2)) == len(y)
    # после сортировки по риску каждый следующий порог добавляет к одобренным одну заявку
    ordered = y[np.argsort(v2)]
    # начальный ноль учитывает вариант без одобрений, всего для 800 разных прогнозов есть 801 вариант
    fa = np.r_[0, np.cumsum(ordered)]
    fn = (1 - y).sum() - np.r_[0, np.cumsum(1 - ordered)]
    print('Минимум ложных отказов при доле ошибочных одобрений не выше 40 %',
          fn[fa <= .4 * y.sum()].min())


# сверяем модели с CSV и сравниваем эффект двух мер на основной и повторной выборках
def main():
    data = Path(__file__).resolve().parent / 'data'
    if not (data / 'model_v2.json').is_file():
        raise SystemExit('Рядом со скриптом нужен каталог data из проекта scoring_audit.')
    models = [json.loads((data / f'model_v{i}.json').read_text(encoding='utf-8')) for i in [1, 2]]
    # выборка 42 воспроизводит демонстрационные данные, на выборке 43 повторяем эксперимент
    for seed in [42, 43]:
        x, y, group = population(seed, 800)
        scores = [1 / (1 + np.exp(-(x @ m['coef'] + m['intercept']))) for m in models]
        if seed == 42:
            # сверяем признаки, прогнозы, группы и исходы с обоими файлами проекта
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
        # сначала меняем только порог одобрения для v2, оставляя коэффициенты модели прежними
        for threshold in range(50, 76, 5):
            print(f'v2, порог {threshold/100:.2f}    ', end='')
            results[threshold] = metrics(scores[1] <= threshold / 100, y, group)
        coef = np.array(models[1]['coef'], dtype=float)
        # во втором сценарии усредняем веса долговой нагрузки из v1 и v2 и возвращаем порог 0,50
        coef[0] = (models[0]['coef'][0] + coef[0]) / 2
        print(f'Коэф. {coef[0]:.4f}, 0.50 ', end='')
        # нулевое значение линейной функции соответствует вероятности дефолта 0,50
        adjusted = metrics((x @ coef + models[1]['intercept']) <= 0, y, group)
        for label, (denial, approval) in [('Порог 0.70', results[70]), ('Средний коэффициент', adjusted)]:
            # эффект обеих мер считаем относительно v2 с исходным порогом 0,50
            saved = results[50][0] - denial
            extra = approval - results[50][1]
            print(f'{label}. Снижение ЛО на {saved}, рост ОО на {extra}.')
        if seed == 42:
            # при таком соотношении цен ошибочного одобрения и ложного отказа суммарные потери совпадают
            ratio = (results[50][0] - adjusted[0]) / (adjusted[1] - results[50][1])
            print(f'Средний коэффициент. Отношение стоимостей ошибок при равных потерях: {ratio:.2f}')


if __name__ == '__main__':
    main()
