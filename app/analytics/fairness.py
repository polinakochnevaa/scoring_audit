# сравниваем доли одобрений между группами в целом и отдельно для погашений и дефолтов
import os
import numpy as np
import pandas as pd
from .quality import ratio

try:
    from fairlearn.metrics import demographic_parity_difference, equalized_odds_difference
except ImportError:
    if os.getenv("REQUIRE_FAIRLEARN") == "1":
        raise
    demographic_parity_difference = equalized_odds_difference = None


# из долей разных групп выбираем крайние значения и вычисляем разницу между ними
def spread(values: list[float | None]) -> float | None:
    # для размаха нужны хотя бы две группы и значение показателя в каждой из них
    if len(values) < 2 or any(value is None for value in values):
        return None
    return max(values) - min(values)


# для каждой группы считаем объём данных и доли одобрений при разных исходах
def group_statistics(frame: pd.DataFrame, minimum: int) -> list[dict]:
    groups = []
    for label, part in frame[frame['group_label'].notna()].groupby('group_label', sort=True):
        # минимальный размер группы проверяем по числу известных решений, даже если исходы известны не все
        decisions = part[part['approved'].notna()]
        both = decisions[decisions['actual_default'].notna()]
        good, bad = both[both['actual_default'].eq(False)], both[both['actual_default'].eq(True)]
        groups.append({'group': label, 'n': len(part), 'decision_n': len(decisions), 'known_n': len(both),
                       'good_n': len(good), 'bad_n': len(bad),
                       'approval_rate': ratio(int(decisions['approved'].sum()), len(decisions)),
                       'tpr': ratio(int(good['approved'].sum()), len(good)),
                       'fpr': ratio(int(bad['approved'].sum()), len(bad)),
                       'eligible': len(decisions) >= minimum})
    return groups


# оцениваем различия только между группами с достаточным числом известных решений
def fairness_metrics(frame: pd.DataFrame, known: pd.DataFrame, groups: list[dict]) -> tuple[dict, str]:
    eligible = [g for g in groups if g['eligible']]
    # разрыв DP равен разности наибольшей и наименьшей долей одобрений
    dp = spread([g['approval_rate'] for g in eligible])
    tpr_gap = spread([g['tpr'] for g in eligible])
    fpr_gap = spread([g['fpr'] for g in eligible])
    # для EO берём больший из двух разрывов по долям одобрений среди погашений и среди дефолтов
    eo = max(tpr_gap, fpr_gap) if tpr_gap is not None and fpr_gap is not None else None
    labels = [g['group'] for g in eligible]
    # если Fairlearn доступен, передаём ему те же группы, которые прошли проверку размера
    if demographic_parity_difference is not None and dp is not None:
        part = frame[frame['group_label'].isin(labels) & frame['approved'].notna()]
        dp = float(demographic_parity_difference(np.zeros(len(part)), part['approved'].astype(int), sensitive_features=part['group_label']))
    if equalized_odds_difference is not None and eo is not None:
        part = known[known['group_label'].isin(labels)]
        eo = float(equalized_odds_difference(1-part['actual_default'].astype(int), part['approved'].astype(int), sensitive_features=part['group_label']))
    return ({'dp_difference': dp, 'eo_difference': eo, 'tpr_gap': tpr_gap, 'fpr_gap': fpr_gap},
            'Fairlearn' if demographic_parity_difference is not None else 'reference formulas')
