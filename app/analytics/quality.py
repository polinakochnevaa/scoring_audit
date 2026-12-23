# метрики классификации зависят от выбранного целевого события, а смысл двух видов ошибок остаётся прежним
import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, roc_auc_score


# делим число событий на число подходящих наблюдений, если такие наблюдения есть
def ratio(numerator: int, denominator: int) -> float | None:
    # при пустой выборке доля не определена, ноль означал бы отсутствие событий
    return numerator / denominator if denominator else None


# по четырём ячейкам матрицы ошибок вычисляем точность, полноту и частоты ошибок
def classification(y: np.ndarray, prediction: np.ndarray) -> dict:
    tn, fp, fn, tp = map(int, confusion_matrix(y, prediction, labels=[0, 1]).ravel())
    return {'precision': ratio(tp, tp + fp), 'recall': ratio(tp, tp + fn),
            'f1': ratio(2 * tp, 2 * tp + fp + fn), 'tpr': ratio(tp, tp + fn),
            'fpr': ratio(fp, fp + tn), 'confusion': {'tn': tn, 'fp': fp, 'fn': fn, 'tp': tp}}


# оцениваем качество прогноза и отдельно подсчитываем последствия ошибочных решений
def quality_metrics(known: pd.DataFrame, outcomes: pd.DataFrame, target: str) -> dict:
    y = known['actual_default'].astype(int).to_numpy()
    # если целевое событие — дефолт, отказ считаем прогнозом дефолта
    prediction = (~known['approved'].astype(bool)).astype(int).to_numpy()
    auc_y, auc_score = outcomes['actual_default'].astype(int), outcomes['score']
    if target == 'repayment':
        # для погашения меняем обозначения классов и берём вероятность погашения, равную 1 − score
        y, prediction = 1 - y, 1 - prediction
        auc_y, auc_score = 1 - auc_y, 1 - auc_score
    result = classification(y, prediction) if len(known) else dict.fromkeys(
        ('precision', 'recall', 'f1', 'tpr', 'fpr', 'confusion'))
    # для сравнения рангов по ROC-AUC в выборке должны присутствовать оба исхода
    result['roc_auc'] = float(roc_auc_score(auc_y, auc_score)) if auc_y.nunique() == 2 else None
    # долю ложных отказов считаем среди погашений, долю ошибочных одобрений — среди дефолтов
    repay = known[known['actual_default'].eq(False)]
    default = known[known['actual_default'].eq(True)]
    result['false_denial'] = ratio(int(repay['approved'].eq(False).sum()), len(repay))
    result['false_approval'] = ratio(int(default['approved'].eq(True).sum()), len(default))
    return result
