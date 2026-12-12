"""Самодостаточный HTML-отчет с графиками и параметрами проверки."""
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import escape
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs
from .models import Audit

TEMPLATES = Path(__file__).parent / 'templates'
env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(['html']))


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
        charts.append(go.Figure(go.Bar(x=[i['value'] for i in items], y=[i['feature'] for i in items], orientation='h')).update_layout(title='Среднее |SHAP|, log-odds дефолта'))
        explanation = result['explanation']
        if explanation.get('summary'):
            summary = go.Figure()
            for item in explanation['summary']:
                summary.add_box(x=item['values'], name=item['feature'], orientation='h', boxpoints='all')
            charts.append(summary.update_layout(title='Распределение знаковых вкладов SHAP', showlegend=False))
        if explanation.get('local'):
            local = explanation['local']
            contributions = local['contributions']
            charts.append(go.Figure(go.Waterfall(x=['База', *[i['feature'] for i in contributions], 'Прогноз'],
                y=[explanation['base_value'], *[i['value'] for i in contributions], 0],
                measure=['absolute', *['relative' for i in contributions], 'total'])).update_layout(
                    title=f'Локальное объяснение: {local["external_key"]}', yaxis_title='log-odds дефолта'))
    return charts


def render_report(audit: Audit, title: str, model_name: str, filename: str) -> str:
    charts = [f.to_html(full_html=False, include_plotlyjs=False, config={'responsive': True}) for f in figures(audit.result)]
    return env.get_template('report.html').render(audit=audit, title=title, model_name=model_name, filename=filename,
                                                  result=audit.result, charts=charts, plotly=get_plotlyjs())


def rename_report_html(html: str, old_title: str, new_title: str) -> str:
    old, new = escape(old_title), escape(new_title)
    head, separator, body = html.partition('</head>')
    head = head.replace(f'<title>{old}</title>', f'<title>{new}</title>', 1)
    body = body.replace(f'<h1>{old}</h1>', f'<h1>{new}</h1>', 1)
    return head + separator + body
