"""Качество классификации и последствия ошибочных решений."""
import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, roc_auc_score


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def classification(y: np.ndarray, prediction: np.ndarray) -> dict:
    tn, fp, fn, tp = map(int, confusion_matrix(y, prediction, labels=[0, 1]).ravel())
    return {'precision': ratio(tp, tp + fp), 'recall': ratio(tp, tp + fn),
            'f1': ratio(2 * tp, 2 * tp + fp + fn), 'tpr': ratio(tp, tp + fn),
            'fpr': ratio(fp, fp + tn), 'confusion': {'tn': tn, 'fp': fp, 'fn': fn, 'tp': tp}}


def quality_metrics(known: pd.DataFrame, outcomes: pd.DataFrame, target: str) -> dict:
    y = known['actual_default'].astype(int).to_numpy()
    prediction = (~known['approved'].astype(bool)).astype(int).to_numpy()
    auc_y, auc_score = outcomes['actual_default'].astype(int), outcomes['score']
    if target == 'repayment':
        y, prediction = 1 - y, 1 - prediction
        auc_y, auc_score = 1 - auc_y, 1 - auc_score
    result = classification(y, prediction) if len(known) else dict.fromkeys(
        ('precision', 'recall', 'f1', 'tpr', 'fpr', 'confusion'))
    result['roc_auc'] = float(roc_auc_score(auc_y, auc_score)) if auc_y.nunique() == 2 else None
    repay = known[known['actual_default'].eq(False)]
    default = known[known['actual_default'].eq(True)]
    result['false_denial'] = ratio(int(repay['approved'].eq(False).sum()), len(repay))
    result['false_approval'] = ratio(int(default['approved'].eq(True).sum()), len(default))
    return result
