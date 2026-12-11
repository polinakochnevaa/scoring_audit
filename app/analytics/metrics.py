"""Расчет метрик, покрытие данных и диагностические правила."""
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score, confusion_matrix
from .explain import explain
from ..schemas import AuditCreate

try:
    from fairlearn.metrics import demographic_parity_difference, equalized_odds_difference
except ImportError:
    demographic_parity_difference = equalized_odds_difference = None


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def spread(values: list[float | None]) -> float | None:
    return max(values) - min(values) if len(values) >= 2 and all(v is not None for v in values) else None


def classification(y: np.ndarray, prediction: np.ndarray) -> dict:
    tn, fp, fn, tp = map(int, confusion_matrix(y, prediction, labels=[0, 1]).ravel())
    return {'precision': ratio(tp, tp + fp), 'recall': ratio(tp, tp + fn),
            'f1': ratio(2 * tp, 2 * tp + fp + fn), 'tpr': ratio(tp, tp + fn),
            'fpr': ratio(fp, fp + tn), 'confusion': {'tn': tn, 'fp': fp, 'fn': fn, 'tp': tp}}


def analyze(rows: list[dict], config: AuditCreate, artifact: dict | None = None,
            baseline: dict | None = None) -> dict:
    frame = pd.DataFrame(rows)
    if config.groups:
        frame = frame[frame['group_label'].isin(config.groups)].copy()
        if set(config.groups) - set(frame['group_label']):
            raise ValueError('Выбраны отсутствующие группы')
    if frame.empty:
        raise ValueError('Нет строк для анализа')
    frame['approved'] = frame['score'].le(config.threshold) if config.decision_source == 'threshold' else frame['decision']
    known = frame[frame['actual_default'].notna() & frame['approved'].notna()]
    outcomes = frame[frame['actual_default'].notna()]
    y = known['actual_default'].astype(int).to_numpy()
    pred = (~known['approved'].astype(bool)).astype(int).to_numpy()
    if config.target == 'repayment':
        y, pred = 1 - y, 1 - pred
    quality = classification(y, pred) if len(known) else {k: None for k in ('precision','recall','f1','tpr','fpr','confusion')}
    # AUC ориентирована на выбранное целевое событие, независимо от порога
    auc_y = outcomes['actual_default'].astype(int)
    auc_score = outcomes['score']
    if config.target == 'repayment':
        auc_y, auc_score = 1 - auc_y, 1 - auc_score
    quality['roc_auc'] = float(roc_auc_score(auc_y, auc_score)) if auc_y.nunique() == 2 else None
    repay = known[known['actual_default'] == False]  # noqa: E712
    quality['false_denial'] = ratio(int((repay['approved'] == False).sum()), len(repay))  # noqa: E712
    grouped = []
    for label, part in frame[frame['group_label'].notna()].groupby('group_label', sort=True):
        decisions = part[part['approved'].notna()]
        both = decisions[decisions['actual_default'].notna()]
        good = both[both['actual_default'] == False]  # noqa: E712
        bad = both[both['actual_default'] == True]  # noqa: E712
        grouped.append({'group': label, 'n': len(part), 'decision_n': len(decisions), 'known_n': len(both),
                        'good_n': len(good), 'bad_n': len(bad), 'approval_rate': ratio(int(decisions['approved'].sum()), len(decisions)),
                        'tpr': ratio(int(good['approved'].sum()), len(good)), 'fpr': ratio(int(bad['approved'].sum()), len(bad)),
                        'eligible': len(decisions) >= config.min_group_size})
    eligible = [g for g in grouped if g['eligible']]
    dp = spread([g['approval_rate'] for g in eligible])
    # для EO требуются оба класса во всех сравниваемых группах
    tpr_gap = spread([g['tpr'] for g in eligible])
    fpr_gap = spread([g['fpr'] for g in eligible])
    eo = max(tpr_gap, fpr_gap) if tpr_gap is not None and fpr_gap is not None else None
    labels = [g['group'] for g in eligible]
    if demographic_parity_difference and dp is not None:
        part = frame[frame['group_label'].isin(labels) & frame['approved'].notna()]
        dp = float(demographic_parity_difference(np.zeros(len(part)), part['approved'].astype(int), sensitive_features=part['group_label']))
    if equalized_odds_difference and eo is not None:
        part = known[known['group_label'].isin(labels)]
        eo = float(equalized_odds_difference(1-part['actual_default'].astype(int), part['approved'].astype(int), sensitive_features=part['group_label']))
    fairness = {'dp_difference': dp, 'eo_difference': eo, 'tpr_gap': tpr_gap, 'fpr_gap': fpr_gap}
    decision_n = int(frame['approved'].notna().sum())
    approval = ratio(int(frame['approved'].sum()), decision_n)
    result = {'n': len(frame), 'coverage': {'outcomes': len(outcomes), 'decisions': decision_n,
              'joint': len(known), 'groups': int(frame['group_label'].notna().sum())}, 'approval_rate': approval,
              'quality': quality, 'fairness': fairness, 'groups': grouped, 'mean_score': float(frame['score'].mean()),
              'fairness_engine': 'Fairlearn' if demographic_parity_difference else 'reference formulas',
              'explanation': explain(frame.to_dict('records'), artifact), 'stability': {}, 'findings': [], 'limits': []}
    bins = np.linspace(0, 1, 11)
    result['histogram'] = {'labels': [f'{a:.1f}–{b:.1f}' for a,b in zip(bins[:-1],bins[1:])],
                           'counts': np.histogram(frame['score'], bins=bins)[0].tolist()}
    def flag(name, value, limit, recommendation, lower=False):
        if value is None:
            result['limits'].append(f'{name}: недостаточно данных для расчета.')
        elif (value < limit if lower else value > limit):
            result['findings'].append({'criterion': name, 'severity': 'high' if abs(value-limit) >= .15 else 'medium',
                'description': f'Значение {value:.3f}; допустимая граница {limit:.3f}.', 'recommendation': recommendation})
    flag('ROC-AUC', quality['roc_auc'], config.min_auc, 'Проверить качество признаков и репрезентативность исходов.', True)
    flag('Ложные отказы', quality['false_denial'], config.max_false_denial, 'Исследовать ошибки отказа и процедуру пересмотра.')
    flag('Demographic parity', dp, config.max_dp, 'Исследовать состав групп, условия отбора и причины различий.')
    flag('Equalized odds', eo, config.max_eo, 'Проверить ошибки по группам и полноту фактических исходов.')
    if len(eligible) != len(grouped):
        result['limits'].append('Малые группы исключены из межгрупповых разностей, но показаны в таблице.')
    if len(known) != len(frame):
        result['limits'].append('Метрики ошибок рассчитаны только на строках с известным исходом и решением; возможна селекция.')
    if len(outcomes) != len(frame):
        result['limits'].append('AUC рассчитана по известным исходам; исходы отказанных заявок могут отсутствовать систематически.')
    if result['coverage']['groups'] != len(frame):
        result['limits'].append('Часть групповых меток отсутствует; межгрупповой анализ использует известные метки.')
    if not result['explanation']['available']:
        result['limits'].append(result['explanation']['reason'])
    if baseline:
        current = {'mean_score': result['mean_score'], 'approval_rate': approval, 'roc_auc': quality['roc_auc'], **fairness}
        previous = {'mean_score': baseline['mean_score'], 'approval_rate': baseline['approval_rate'],
                    'roc_auc': baseline['quality']['roc_auc'], **baseline['fairness']}
        for name, value in current.items():
            old = previous[name]
            delta = value - old if value is not None and old is not None else None
            result['stability'][name] = {'previous': old, 'current': value, 'delta': delta}
            flag(f'Дрейф {name}', abs(delta) if delta is not None else None, config.max_drift, 'Проверить сопоставимость выборок и изменение распределений.')
    else:
        result['limits'].append('Устойчивость не оценена: не выбрана базовая проверка.')
    result['limits'].append('Пороги учебные; различия описательные, без статистического доказательства причинности. Не юридическое заключение.')
    severity = {f['severity'] for f in result['findings']}
    result['risk'] = 'high' if 'high' in severity else 'medium' if severity else 'insufficient' if len(result['limits']) > 1 else 'low'
    return result
