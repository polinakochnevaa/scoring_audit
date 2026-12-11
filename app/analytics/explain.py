"""SHAP только для известной модели, прогнозы которой совпадают с CSV."""
import numpy as np
from scipy.special import expit


def explain(rows: list[dict], artifact: dict | None) -> dict:
    if not artifact or artifact.get('kind') != 'linear_logit':
        return {'available': False, 'reason': 'Нет доступной поддерживаемой модели и ее параметров.'}
    features = artifact['features']
    if any(not all(f in row['features'] for f in features) for row in rows):
        return {'available': False, 'reason': 'Отсутствуют необходимые признаки модели.'}
    x = np.array([[row['features'][f] for f in features] for row in rows])
    coef = np.array(artifact['coef'])
    intercept = artifact['intercept']
    if not np.allclose(expit(x @ coef + intercept), [row['score'] for row in rows], atol=1e-6, rtol=0):
        return {'available': False, 'reason': 'Прогнозы CSV не совпадают с прогнозами зарегистрированной модели.'}
    try:
        import shap
        # независимый фон из обучающей выборки, значения в единицах log-odds
        explainer = shap.LinearExplainer((coef, intercept), np.array(artifact['background']))
        values = explainer(x[:500]).values
        importance = np.abs(values).mean(axis=0)
        return {'available': True, 'unit': 'log-odds дефолта', 'sample_size': min(500, len(x)),
                'importance': sorted([{'feature': f, 'value': float(v)} for f, v in zip(features, importance)],
                                     key=lambda item: -item['value'])}
    except (ImportError, ValueError, RuntimeError) as exc:
        return {'available': False, 'reason': f'SHAP недоступен: {type(exc).__name__}.'}
