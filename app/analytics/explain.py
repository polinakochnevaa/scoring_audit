# перед расчётом SHAP проверяем, что зарегистрированная модель воспроизводит прогнозы из CSV
import numpy as np
from scipy.special import expit


# возвращаем общую важность признаков и разбор первой заявки либо причину недоступности SHAP
def explain(rows: list[dict], artifact: dict | None) -> dict:
    if not artifact or artifact.get('kind') != 'linear_logit':
        return {'available': False, 'reason': 'Нет доступной поддерживаемой модели и ее параметров.'}
    features = artifact['features']
    if any(not all(f in row['features'] for f in features) for row in rows):
        return {'available': False, 'reason': 'Отсутствуют необходимые признаки модели.'}
    # порядок признаков берём из модели, поскольку каждому столбцу соответствует свой коэффициент
    x = np.array([[row['features'][f] for f in features] for row in rows])
    coef = np.array(artifact['coef'])
    intercept = artifact['intercept']
    if not np.allclose(expit(x @ coef + intercept), [row['score'] for row in rows], atol=1e-6, rtol=0):
        return {'available': False, 'reason': 'Прогнозы CSV не совпадают с прогнозами зарегистрированной модели.'}
    try:
        import shap
        # фоновая выборка задаёт точку отсчёта для вкладов признаков
        explainer = shap.LinearExplainer((coef, intercept), np.array(artifact['background']))
        # ограничиваем расчёт первыми 500 заявками, для локального разбора берём первую из них
        sample = explainer(x[:500])
        values = sample.values
        base = float(np.asarray(sample.base_values).reshape(-1)[0])
        # сумма базового значения и вкладов даёт логарифм шансов, функция expit возвращает вероятность
        reconstructed = expit(base + values.sum(axis=1))
        if not np.all(np.isfinite(values)) or not np.allclose(reconstructed, [r['score'] for r in rows[:500]], atol=1e-6, rtol=0):
            return {'available': False, 'reason': 'SHAP не воспроизводит модельный прогноз с заданной точностью.'}
        # усредняем модули вкладов, чтобы положительные и отрицательные значения не погашали друг друга
        importance = np.abs(values).mean(axis=0)
        return {'available': True, 'unit': 'log-odds дефолта', 'sample_size': min(500, len(x)),
                'base_value': base,
                'local': {'external_key': rows[0]['external_key'], 'score': float(rows[0]['score']),
                          'contributions': [{'feature': f, 'value': float(v), 'input': float(z)} for f,v,z in zip(features, values[0], x[0])]},
                'summary': [{'feature': f, 'values': values[:150,i].tolist(), 'inputs': x[:150,i].tolist()} for i,f in enumerate(features)],
                'importance': sorted([{'feature': f, 'value': float(v)} for f, v in zip(features, importance)],
                                     key=lambda item: -item['value'])}
    except (ImportError, ValueError, RuntimeError) as exc:
        return {'available': False, 'reason': f'SHAP недоступен: {type(exc).__name__}.'}
