# синтетические заявки позволяют сравнить две модели на одних и тех же заёмщиках
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from scipy.special import expit

FEATURES = ['feature_debt_ratio', 'feature_income_index', 'feature_history_index']


# по заданному начальному значению генератора воспроизводим признаки, исходы и группы заявок
def population(seed: int, n: int, shift: float = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    groups = rng.choice(['A', 'B'], n)
    # в группах различаются распределения долговой нагрузки и дохода
    debt = np.clip(rng.normal(.45 + .18 * (groups == 'B') + shift, .18, n), 0, 1)
    income = np.clip(rng.normal(.65 - .15 * (groups == 'B'), .2, n), 0, 1)
    history = rng.uniform(0, 1, n)
    x = np.column_stack([debt, income, history])
    # вероятность дефолта зависит от трёх признаков, метка группы напрямую в формулу не входит
    probability = expit(-1.0 + 3.8 * debt - 2.4 * income - 1.8 * history)
    return x, (rng.random(n) < probability).astype(int), groups


# обучаем логистическую регрессию и сохраняем параметры, достаточные для расчёта SHAP
def demo_artifact(version: int) -> dict:
    x, y, _ = population(23, 4000)
    model = LogisticRegression(random_state=23).fit(x, y)
    weights = model.coef_[0].copy()
    if version == 2:
        # во второй версии усиливаем только влияние долговой нагрузки, оставляя остальные веса прежними
        weights[0] *= 1.7
    return {'kind': 'linear_logit', 'features': FEATURES, 'coef': weights.tolist(),
            'intercept': float(model.intercept_[0]), 'background': x[:100].tolist()}


# формируем таблицу в том же формате, который принимает загрузчик CSV
def demo_frame(version: int, n: int = 800) -> pd.DataFrame:
    # для обеих версий берём одну контрольную выборку с другим начальным значением генератора
    x, y, groups = population(42, n)
    artifact = demo_artifact(version)
    score = expit(x @ artifact['coef'] + artifact['intercept'])
    frame = pd.DataFrame(x, columns=FEATURES)
    frame.insert(0, 'group_label', groups)
    frame.insert(0, 'actual_default', y)
    frame.insert(0, 'decision', (score <= .5).astype(int))
    frame.insert(0, 'score', score)
    frame.insert(0, 'external_key', [f'SYN-{i:05}' for i in range(n)])
    return frame
