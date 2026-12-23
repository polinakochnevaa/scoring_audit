# отчёт содержит результаты проверки и графики в одном HTML-файле
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import escape
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs
from .models import Audit

TEMPLATES = Path(__file__).parent / 'templates'
env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(['html']))
# по ключам из результатов подставляем русские названия показателей в таблицы отчёта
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
# для признаков вне этого словаря на графиках остаются названия столбцов из CSV
FEATURE_LABELS = {
    'feature_debt_ratio': 'Долговая нагрузка', 'feature_income_index': 'Индекс дохода',
    'feature_history_index': 'Индекс кредитной истории',
}


# состав графиков зависит от наличия групповых меток и проверенного объяснения модели
def figures(result: dict) -> list:
    # высота столбца показывает число заявок в данном интервале вероятности дефолта
    hist = result['histogram']
    charts = [go.Figure(go.Bar(x=hist['labels'], y=hist['counts'])).update_layout(title='Распределение вероятностей дефолта')]
    # для каждой группы показываем долю одобрений в целом, среди погашений и среди дефолтов
    if result['groups']:
        groups = result['groups']
        chart = go.Figure()
        for key, name in [('approval_rate','Одобрения'),('tpr','Одобрения без дефолта (TPR)'),('fpr','Одобрения с дефолтом (FPR)')]:
            chart.add_bar(x=[g['group'] for g in groups], y=[g[key] for g in groups], name=name)
        charts.append(chart.update_layout(title='Сравнение групп', barmode='group', yaxis_range=[0,1]))
    # средний модуль вклада SHAP показывает силу влияния признака без учёта направления
    if result['explanation']['available']:
        items = result['explanation']['importance']
        charts.append(go.Figure(go.Bar(x=[i['value'] for i in items], y=[FEATURE_LABELS.get(i['feature'], i['feature']) for i in items], orientation='h')).update_layout(title='Средний абсолютный вклад SHAP', yaxis={'automargin': True, 'autorange': 'reversed'}))
        explanation = result['explanation']
        # каждая точка показывает вклад признака для одной заявки, знак указывает направление влияния
        if explanation.get('summary'):
            summary = go.Figure()
            for item in explanation['summary']:
                summary.add_box(x=item['values'], name=FEATURE_LABELS.get(item['feature'], item['feature']), orientation='h', boxpoints='all')
            charts.append(summary.update_layout(title='Распределение вкладов SHAP', showlegend=False, yaxis={'automargin': True}))
        # для одной заявки показываем, как вклады признаков меняют базовый логарифм шансов дефолта
        if explanation.get('local'):
            local = explanation['local']
            contributions = local['contributions']
            # последний столбец Plotly вычисляет сам, складывая базовое значение и вклады со знаком
            charts.append(go.Figure(go.Waterfall(x=['База', *[FEATURE_LABELS.get(i['feature'], i['feature']) for i in contributions], 'Прогноз'],
                y=[explanation['base_value'], *[i['value'] for i in contributions], 0],
                measure=['absolute', *['relative' for i in contributions], 'total'])).update_layout(
                    title=f'Локальное объяснение: {local["external_key"]}', yaxis_title='log-odds дефолта'))
    return charts


# объединяем сохранённые результаты, подписи и графики в самостоятельный HTML-документ
def render_report(audit: Audit, title: str, model_name: str, filename: str) -> str:
    # встраиваем библиотеку Plotly один раз в шаблон, чтобы не дублировать её в каждом графике
    charts = [figure.update_layout(template='plotly_white', colorway=['#9a5b7a', '#a66c24', '#527b9c']).to_html(
        full_html=False, include_plotlyjs=False, config={'responsive': True, 'displaylogo': False}
    ) for figure in figures(audit.result)]
    # в шаблоне одинаковые рекомендации по изменению нескольких метрик выводятся один раз
    drift_criteria = {f['criterion'] for f in audit.result['findings'] if f['criterion'].startswith('Дрейф ')}
    return env.get_template('report.html').render(
        audit=audit, title=title, model_name=model_name, filename=filename, result=audit.result,
        charts=charts, plotly=get_plotlyjs(), metric_labels=METRIC_LABELS, settings_labels=SETTINGS_LABELS,
        drift_criteria=drift_criteria,
    )


# экранируем оба названия, чтобы специальные символы не нарушили разметку отчёта
def rename_report_html(html: str, old_title: str, new_title: str) -> str:
    # меняем только заголовки страницы и отчёта, сохраняя исходные графики и заключение
    old, new = escape(old_title), escape(new_title)
    head, separator, body = html.partition('</head>')
    head = head.replace(f'<title>{old}</title>', f'<title>{new}</title>', 1)
    body = body.replace(f'<h1>{old}</h1>', f'<h1>{new}</h1>', 1)
    return head + separator + body
