"""Межгрупповые метрики с явными условиями вычислимости."""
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


def spread(values: list[float | None]) -> float | None:
    if len(values) < 2 or any(value is None for value in values):
        return None
    return max(values) - min(values)


def group_statistics(frame: pd.DataFrame, minimum: int) -> list[dict]:
    groups = []
    for label, part in frame[frame['group_label'].notna()].groupby('group_label', sort=True):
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


def fairness_metrics(frame: pd.DataFrame, known: pd.DataFrame, groups: list[dict]) -> tuple[dict, str]:
    eligible = [g for g in groups if g['eligible']]
    dp = spread([g['approval_rate'] for g in eligible])
    tpr_gap = spread([g['tpr'] for g in eligible])
    fpr_gap = spread([g['fpr'] for g in eligible])
    eo = max(tpr_gap, fpr_gap) if tpr_gap is not None and fpr_gap is not None else None
    labels = [g['group'] for g in eligible]
    if demographic_parity_difference is not None and dp is not None:
        part = frame[frame['group_label'].isin(labels) & frame['approved'].notna()]
        dp = float(demographic_parity_difference(np.zeros(len(part)), part['approved'].astype(int), sensitive_features=part['group_label']))
    if equalized_odds_difference is not None and eo is not None:
        part = known[known['group_label'].isin(labels)]
        eo = float(equalized_odds_difference(1-part['actual_default'].astype(int), part['approved'].astype(int), sensitive_features=part['group_label']))
    return ({'dp_difference': dp, 'eo_difference': eo, 'tpr_gap': tpr_gap, 'fpr_gap': fpr_gap},
            'Fairlearn' if demographic_parity_difference is not None else 'reference formulas')
