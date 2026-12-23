# для каждой проверки собираем показатели качества, различия между группами и изменения относительно базы
import numpy as np
import pandas as pd
from .explain import explain
from .fairness import fairness_metrics, group_statistics
from .quality import quality_metrics, ratio, classification
from .stability import compare
from .toxicity import evaluate
from ..schemas import AuditCreate


# отбираем заявки по настройкам и собираем единый результат для интерфейса и отчёта
def analyze(rows: list[dict], config: AuditCreate, artifact: dict | None = None,
            baseline: dict | None = None) -> dict:
    frame = pd.DataFrame(rows)
    if frame.empty:
        raise ValueError('Нет строк для анализа')
    # если выбраны группы, все показатели проверки считаем только для их заявок
    if config.groups:
        frame = frame[frame['group_label'].isin(config.groups)].copy()
        if set(config.groups) - set(frame['group_label']):
            raise ValueError('Выбраны отсутствующие группы')
    # при выборе threshold одобряем заявку, если score не выше порога, при recorded берём решение из CSV
    frame['approved'] = frame['score'].le(config.threshold) if config.decision_source == 'threshold' else frame['decision']
    # для подсчёта ошибок нужны решение и исход, для ROC-AUC достаточно прогноза и исхода
    known = frame[frame['actual_default'].notna() & frame['approved'].notna()]
    outcomes = frame[frame['actual_default'].notna()]
    grouped = group_statistics(frame, config.min_group_size)
    fairness, engine = fairness_metrics(frame, known, grouped)
    decision_n = int(frame['approved'].notna().sum())
    # фиксируем десять одинаковых интервалов для гистограммы и последующего расчёта PSI
    bins = np.linspace(0, 1, 11)
    # по числу известных исходов и решений можно понять, сколько заявок вошло в расчёт каждой метрики
    result = {'n': len(frame), 'coverage': {'outcomes': len(outcomes), 'decisions': decision_n,
              'joint': len(known), 'groups': int(frame['group_label'].notna().sum())},
              'approval_rate': ratio(int(frame['approved'].sum()), decision_n),
              'quality': quality_metrics(known, outcomes, config.target), 'fairness': fairness,
              'groups': grouped, 'mean_score': float(frame['score'].mean()), 'fairness_engine': engine,
              'explanation': explain(frame.to_dict('records'), artifact), 'findings': [], 'limits': [],
              'histogram': {'labels': [f'{a:.1f}–{b:.1f}' for a,b in zip(bins[:-1],bins[1:])],
                            'counts': np.histogram(frame['score'], bins=bins)[0].tolist()}}
    # предупреждения поясняют, какие ограничения выборки нужно учесть при чтении результатов
    if any(not g['eligible'] for g in grouped):
        result['limits'].append('Малые группы исключены из межгрупповых разностей, но показаны в таблице.')
    if any(g['eligible'] and min(g['good_n'], g['bad_n']) < 5 for g in grouped):
        result['limits'].append('В отдельных группах менее 5 исходов одного класса; оценки ошибок нестабильны.')
    if len(known) != len(frame):
        result['limits'].append('Метрики ошибок рассчитаны только на строках с известным исходом и решением; возможна селекция.')
    if len(outcomes) != len(frame):
        result['limits'].append('AUC рассчитана по известным исходам; исходы отказанных заявок могут отсутствовать систематически.')
    if result['coverage']['groups'] != len(frame):
        result['limits'].append('Часть групповых меток отсутствует; межгрупповой анализ использует известные метки.')
    # сначала вычисляем изменения относительно базы, затем проверяем их по границам риска
    result['stability'], result['comparison_warnings'] = compare(result, baseline)
    result['limits'].extend(result['comparison_warnings'])
    evaluate(result, config)
    result['limits'].append('Пороги учебные; различия описательные, без статистического доказательства причинности. Не юридическое заключение.')
    return result
