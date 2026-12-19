"""Самодостаточный HTML-отчет с графиками и параметрами проверки."""
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import escape
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs
from .models import Audit

TEMPLATES = Path(__file__).parent / 'templates'
env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(['html']))
METRIC_LABELS = {
    'roc_auc': 'ROC-AUC', 'precision': 'Точность (precision)', 'recall': 'Полнота (recall)',
    'f1': 'F1', 'tpr': 'TPR', 'fpr': 'FPR', 'psi': 'PSI',
    'false_denial': 'Ложные отказы', 'false_approval': 'Ошибочные одобрения',
    'dp_difference': 'Разница долей одобрения (DP)', 'eo_difference': 'Разница частот ошибок (EO)',
    'tpr_gap': 'Разница TPR', 'fpr_gap': 'Разница FPR',
    'approval_rate': 'Доля одобрений', 'mean_score': 'Средний риск дефолта',
}
METRIC_LABELS.update({'Demographic parity': METRIC_LABELS['dp_difference'], 'Equalized odds': METRIC_LABELS['eo_difference']})
SETTINGS_LABELS = {
    'title': 'Название', 'dataset_id': 'Номер выборки', 'baseline_id': 'Номер базовой проверки',
    'threshold': 'Порог вероятности дефолта', 'decision_source': 'Источник решений',
    'target': 'Целевое событие', 'min_group_size': 'Минимум решений в группе', 'groups': 'Группы',
    'max_dp': 'Максимум разницы одобрений (DP)', 'max_eo': 'Максимум разницы ошибок (EO)',
    'min_auc': 'Минимум ROC-AUC', 'max_false_denial': 'Максимум ложных отказов',
    'max_false_approval': 'Максимум ошибочных одобрений',
    'max_drift': 'Максимум абсолютного дрейфа', 'max_psi': 'Максимум PSI',
}
FEATURE_LABELS = {
    'feature_debt_ratio': 'Долговая нагрузка', 'feature_income_index': 'Индекс дохода',
    'feature_history_index': 'Индекс кредитной истории',
}


def figures(result: dict) -> list:
    hist = result['histogram']
    charts = [go.Figure(go.Bar(x=hist['labels'], y=hist['counts'])).update_layout(title='Распределение вероятностей дефолта')]
    if result['groups']:
        groups = result['groups']
        chart = go.Figure()
        for key, name in [('approval_rate','Одобрения'),('tpr','Одобрения без дефолта (TPR)'),('fpr','Одобрения с дефолтом (FPR)')]:
            chart.add_bar(x=[g['group'] for g in groups], y=[g[key] for g in groups], name=name)
        charts.append(chart.update_layout(title='Сравнение групп', barmode='group', yaxis_range=[0,1]))
    if result['explanation']['available']:
        items = result['explanation']['importance']
        charts.append(go.Figure(go.Bar(x=[i['value'] for i in items], y=[FEATURE_LABELS.get(i['feature'], i['feature']) for i in items], orientation='h')).update_layout(title='Средний абсолютный вклад SHAP', yaxis={'automargin': True, 'autorange': 'reversed'}))
        explanation = result['explanation']
        if explanation.get('summary'):
            summary = go.Figure()
            for item in explanation['summary']:
                summary.add_box(x=item['values'], name=FEATURE_LABELS.get(item['feature'], item['feature']), orientation='h', boxpoints='all')
            charts.append(summary.update_layout(title='Распределение вкладов SHAP', showlegend=False, yaxis={'automargin': True}))
        if explanation.get('local'):
            local = explanation['local']
            contributions = local['contributions']
            charts.append(go.Figure(go.Waterfall(x=['База', *[FEATURE_LABELS.get(i['feature'], i['feature']) for i in contributions], 'Прогноз'],
                y=[explanation['base_value'], *[i['value'] for i in contributions], 0],
                measure=['absolute', *['relative' for i in contributions], 'total'])).update_layout(
                    title=f'Локальное объяснение: {local["external_key"]}', yaxis_title='log-odds дефолта'))
    return charts


def render_report(audit: Audit, title: str, model_name: str, filename: str) -> str:
    charts = [figure.update_layout(template='plotly_white', colorway=['#9a5b7a', '#a66c24', '#527b9c']).to_html(
        full_html=False, include_plotlyjs=False, config={'responsive': True, 'displaylogo': False}
    ) for figure in figures(audit.result)]
    drift_criteria = {f['criterion'] for f in audit.result['findings'] if f['criterion'].startswith('Дрейф ')}
    return env.get_template('report.html').render(
        audit=audit, title=title, model_name=model_name, filename=filename, result=audit.result,
        charts=charts, plotly=get_plotlyjs(), metric_labels=METRIC_LABELS, settings_labels=SETTINGS_LABELS,
        drift_criteria=drift_criteria,
    )


def rename_report_html(html: str, old_title: str, new_title: str) -> str:
    old, new = escape(old_title), escape(new_title)
    head, separator, body = html.partition('</head>')
    head = head.replace(f'<title>{old}</title>', f'<title>{new}</title>', 1)
    body = body.replace(f'<h1>{old}</h1>', f'<h1>{new}</h1>', 1)
    return head + separator + body
