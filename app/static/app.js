'use strict';
const $ = id => document.getElementById(id);
const roles = { admin: 'Администратор', analyst: 'Риск-аналитик', validator: 'Специалист по валидации', manager: 'Руководитель' };
const risks = { high: 'Высокий', medium: 'Средний', low: 'Низкий', insufficient: 'Недостаточно данных' };
const names = { roc_auc: 'ROC-AUC', precision: 'Precision', recall: 'Recall', f1: 'F1', tpr: 'TPR', fpr: 'FPR', false_denial: 'Ложные отказы', dp_difference: 'Demographic parity difference', eo_difference: 'Equalized odds difference', tpr_gap: 'Разница TPR', fpr_gap: 'Разница FPR', mean_score: 'Средний риск дефолта', approval_rate: 'Доля одобрений' };
let user = null, page = 'dashboard';
let registry = { models: [], datasets: [], audits: [] };
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = value => value == null ? '—' : Number(value).toFixed(3);
const pct = value => value == null ? '—' : (value * 100).toFixed(1) + '%';
const date = value => value ? new Date(value.endsWith('Z') || /[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z').toLocaleString('ru-RU') : '—';
const canWrite = () => user.role !== 'manager';
const isAdmin = () => user.role === 'admin';
const risk = value => `<span class="risk ${esc(value)}">${esc(risks[value] || value)}</span>`;
async function api(path, method = 'GET', body = null) {
    const headers = { 'X-Requested-With': 'ScoringAudit' };
    if (body && !(body instanceof FormData)) {
        headers['Content-Type'] = 'application/json';
        body = JSON.stringify(body);
    }
    const res = await fetch('/api' + path, { method, headers, body });
    if (!res.ok) {
        const data = await res.json().catch(() => ({ detail: res.statusText }));
        const detail = data.detail;
        throw new Error(Array.isArray(detail) ? detail.map(x => `${x.loc.join('.')}: ${x.msg}`).join('\n') : detail || 'Ошибка запроса');
    }
    return res.json();
}
function notice(message, success = false) { $('notice').hidden = !message; $('notice').textContent = message; $('notice').className = success ? 'success' : ''; }
function head(title, description, actions = '') { return `<div class="page-head"><div><h1>${esc(title)}</h1><p>${esc(description)}</p></div><div class="actions">${actions}</div></div>`; }
function btn(label, action, id = '', cls = 'secondary small') { return `<button class="${cls}" data-action="${esc(action)}" data-id="${esc(id)}">${esc(label)}</button>`; }
function table(headers, rows) { return `<div class="table-wrap"><table><thead><tr>${headers.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.length ? rows.map(r => `<tr>${r.map(x => `<td>${x}</td>`).join('')}</tr>`).join('') : `<tr><td colspan="${headers.length}">Нет записей</td></tr>`}</tbody></table></div>`; }
function cards(items) { return `<div class="cards">${items.map(([name, value]) => `<div class="card"><span>${esc(name)}</span><strong>${esc(value)}</strong></div>`).join('')}</div>`; }
function modelName(id) { const m = registry.models.find(x => x.id === id); return m ? `${m.name} / ${m.version}` : `#${id}`; }
function datasetName(id) { return registry.datasets.find(x => x.id === id)?.filename || `#${id}`; }
function options(items, label, selected = null) { return items.map(x => `<option value="${esc(x.id)}" ${x.id === selected ? 'selected' : ''}>${esc(label(x))}</option>`).join(''); }
function field(name, label, value = '', type = 'text', extra = '') { return `<label>${esc(label)}<input name="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`; }
function textArea(name, label, value = '') { return `<label>${esc(label)}<textarea name="${name}">${esc(value)}</textarea></label>`; }
function selectField(name, label, html, extra = '') { return `<label>${esc(label)}<select name="${name}" ${extra}>${html}</select></label>`; }
function modal(title, fields, submit) { $('modal-title').textContent = title; $('modal-fields').innerHTML = fields; $('modal-error').textContent = ''; $('modal').showModal(); $('modal-form').onsubmit = async (e) => { e.preventDefault(); const button = e.submitter; button.disabled = true; try {
    await submit(Object.fromEntries(new FormData(e.target)), new FormData(e.target));
    $('modal').close();
    await navigate(page);
    notice('Изменения сохранены', true);
}
catch (err) {
    $('modal-error').textContent = err.message;
}
finally {
    button.disabled = false;
} }; }
$('modal-cancel').onclick = () => $('modal').close();
async function loadRegistry() { const [models, datasets, audits] = await Promise.all(['/models', '/datasets', '/audits'].map(p => api(p))); registry = { models, datasets, audits }; }
function auditRows(items) { return items.map(a => [esc(a.title), esc(modelName(a.model_id)), esc(datasetName(a.dataset_id)), risk(a.result.risk), esc(date(a.finished_at)), esc(a.status), btn('Открыть', 'detail', a.id) + (isAdmin() ? btn('Удалить', 'delete-audits', a.id, 'danger small') : '')]); }
function history(items) { return table(['Проверка', 'Модель', 'Выборка', 'Риск', 'Дата', 'Статус', 'Действия'], auditRows(items)); }
async function navigate(next) { page = next; notice(''); document.querySelectorAll('nav button').forEach(b => b.classList.toggle('active', b.dataset.page === next)); $('content').innerHTML = '<p>Загрузка…</p>'; try {
    await loadRegistry();
    if (next === 'dashboard')
        dashboard();
    else if (next === 'models')
        modelsPage();
    else if (next === 'datasets')
        datasetsPage();
    else if (next === 'audits')
        auditsPage();
    else if (next === 'new')
        await newPage();
    else if (next === 'reports')
        await reportsPage();
    else if (next === 'users')
        await usersPage();
    else if (next === 'logs')
        await logsPage();
}
catch (e) {
    notice(e.message);
    $('content').innerHTML = '';
} }
function dashboard() { const latest = registry.audits[0]; $('content').innerHTML = head('Обзор', 'Мониторинг качества и рисков скоринговых алгоритмов', canWrite() ? btn('Новая проверка', 'new', '', '') : '') + cards([['Версии моделей', registry.models.length], ['Наборы данных', registry.datasets.length], ['Проверки', registry.audits.length], ['Высокий риск', registry.audits.filter(a => a.result.risk === 'high').length]]) + (latest ? `<section class="panel"><h2>Последняя проверка · ${esc(latest.title)}</h2>${risk(latest.result.risk)}${cards([['ROC-AUC', fmt(latest.result.quality.roc_auc)], ['Одобрения', pct(latest.result.approval_rate)], ['Разница одобрений', pct(latest.result.fairness.dp_difference)]])}<div id="trend" class="chart"></div></section>` : '') + `<section class="panel"><h2>Последние проверки</h2>${history(registry.audits.slice(0, 5))}</section>`; if (latest)
    plot('trend', [{ x: [...registry.audits].reverse().map(a => a.title), y: [...registry.audits].reverse().map(a => a.result.quality.roc_auc), type: 'scatter', mode: 'lines+markers', name: 'ROC-AUC' }], 'Динамика ROC-AUC (с учетом состава выборок)'); }
function modelsPage() { $('content').innerHTML = head('Реестр моделей', 'Версионирование и описание проверяемых алгоритмов', canWrite() ? btn('Добавить модель', 'add-model', '', '') : '') + `<section class="panel">${table(['Название', 'Версия', 'Описание', 'Дата', 'Действия'], registry.models.map(m => [esc(m.name), esc(m.version), esc(m.description), esc(date(m.created_at)), (canWrite() ? btn('Изменить', 'edit-model', m.id) : '') + (isAdmin() ? btn('Удалить', 'delete-models', m.id, 'danger small') : '')]))}</section>`; }
function datasetsPage() { $('content').innerHTML = head('Наборы данных', 'Обезличенные CSV и метаданные выборок', canWrite() ? btn('Загрузить CSV', 'upload', '', '') : '') + `<section class="panel"><p class="form-note">Обязательные столбцы: external_key, score (вероятность дефолта от 0 до 1). Дополнительно: decision (1 = одобрение), actual_default (1 = дефолт), group_label и числовые feature_*. Не загружайте персональные данные.</p>${table(['Файл', 'Модель', 'Строки', 'Дата', 'Действия'], registry.datasets.map(d => [esc(d.filename), esc(modelName(d.model_id)), d.row_count, esc(date(d.uploaded_at)), (canWrite() ? btn('Переименовать', 'edit-dataset', d.id) : '') + (isAdmin() ? btn('Удалить', 'delete-datasets', d.id, 'danger small') : '')]))}</section>`; }
function auditsPage() { $('content').innerHTML = head('История проверок', 'Фильтрация результатов по модели, дате и статусу') + `<section class="panel"><div class="filters">${selectField('model', 'Модель', '<option value="">Все</option>' + options(registry.models, m => m.name + ' / ' + m.version))}${field('from', 'Дата с', '', 'date')}${field('to', 'Дата по', '', 'date')}${selectField('status', 'Статус', '<option value="">Все</option><option value="completed">Завершена</option>')}</div><div id="history"></div></section>`; const filter = () => { const v = n => document.querySelector(`[name=${n}]`).value; $('history').innerHTML = history(registry.audits.filter(a => (!v('model') || a.model_id === Number(v('model'))) && (!v('from') || a.finished_at.slice(0, 10) >= v('from')) && (!v('to') || a.finished_at.slice(0, 10) <= v('to')) && (!v('status') || a.status === v('status')))); }; document.querySelectorAll('.filters input,.filters select').forEach(el => el.onchange = filter); filter(); }
async function newPage() { if (!canWrite())
    return; const number = (n, l, v, min = 0, max = 1, step = .01) => field(n, l, v, 'number', `required min="${min}" max="${max}" step="${step}"`); $('content').innerHTML = head('Новая проверка', 'Настройка диагностических критериев') + `<form id="audit-form" class="panel"><div class="grid">${field('title', 'Название', 'Новая проверка', 'text', 'required maxlength="150"')}${selectField('dataset_id', 'Выборка', options(registry.datasets, d => d.filename + ' / ' + modelName(d.model_id)), 'required')}${selectField('baseline_id', 'Базовая проверка', '<option value="">Без сравнения</option>' + options(registry.audits, a => a.title))}${selectField('target', 'Целевое событие', '<option value="repayment">Погашение</option><option value="default">Дефолт</option>')}${selectField('decision_source', 'Источник решений', '<option value="threshold">По порогу</option><option value="recorded">Фактические решения CSV</option>')}${number('threshold', 'Порог вероятности дефолта', .5)}${selectField('groups', 'Группы (пусто = все)', '', 'multiple')}${number('min_group_size', 'Минимум решений в группе', 20, 2, 10000, 1)}</div><h2 style="margin-top:24px">Контрольные значения</h2><div class="grid">${number('max_dp', 'Максимум DP difference', .15)}${number('max_eo', 'Максимум EO difference', .15)}${number('min_auc', 'Минимум ROC-AUC', .65)}${number('max_false_denial', 'Максимум ложных отказов', .25)}${number('max_drift', 'Максимум абсолютного дрейфа', .1)}</div><p class="form-note">Пороги учебные. Для сравнения параметры групп, источника решения, целевого события и порога должны совпадать.</p><button>Запустить анализ</button></form>`; const form = $('audit-form'); const refresh = async () => { if (!form.dataset_id.value)
    return; const groups = await api('/datasets/' + form.dataset_id.value + '/groups'); form.groups.innerHTML = groups.map(g => `<option value="${esc(g)}">${esc(g)}</option>`).join(''); }; form.dataset_id.onchange = () => refresh().catch(e => notice(e.message)); await refresh(); form.onsubmit = async (e) => { e.preventDefault(); const b = e.submitter; b.disabled = true; try {
    const data = Object.fromEntries(new FormData(form));
    for (const key of ['dataset_id', 'threshold', 'max_dp', 'max_eo', 'min_auc', 'max_false_denial', 'max_drift', 'min_group_size'])
        data[key] = Number(data[key]);
    data.baseline_id = data.baseline_id ? Number(data.baseline_id) : null;
    data.groups = [...form.groups.selectedOptions].map(x => x.value);
    const audit = await api('/audits', 'POST', data);
    await detail(audit.id);
}
catch (err) {
    notice(err.message);
}
finally {
    b.disabled = false;
} }; }
function plot(id, traces, title, extra = {}) { if (!window.Plotly)
    return; Plotly.newPlot(id, traces, { title: { text: title, font: { size: 15 } }, margin: { l: 65, r: 15, t: 45, b: 65 }, font: { family: 'system-ui', color: '#142b36' }, paper_bgcolor: '#fff', plot_bgcolor: '#fff', colorway: ['#176c65', '#e6a650', '#527b9c'], ...extra }, { responsive: true, displaylogo: false }); }
async function detail(id) { page = 'audits'; notice(''); await loadRegistry(); const a = await api('/audits/' + id), r = a.result, q = r.quality; const metrics = { ...q, ...r.fairness }; delete metrics.confusion; const c = q.confusion; $('content').innerHTML = head(a.title, `${modelName(a.model_id)} · ${datasetName(a.dataset_id)} · ${date(a.finished_at)}`, btn('Назад', 'audits') + btn('Сформировать отчет', 'report', id, '') + (['admin', 'validator'].includes(user.role) ? btn('Заключение', 'conclusion', id) : '')) + `<section class="panel"><h2>Диагностическая оценка ${risk(r.risk)}</h2>${cards([['Заявки', r.n], ['ROC-AUC', fmt(q.roc_auc)], ['Одобрения', pct(r.approval_rate)], ['Ложные отказы', pct(q.false_denial)]])}<p class="form-note">Известные исходы: ${r.coverage.outcomes}/${r.n}; известные решения: ${r.coverage.decisions}/${r.n}; совместное покрытие: ${r.coverage.joint}/${r.n}; групповые метки: ${r.coverage.groups}/${r.n}. Движок: ${esc(r.fairness_engine)}.</p><p>Целевое событие: ${a.settings.target === 'repayment' ? 'погашение' : 'дефолт'}; порог: ${a.threshold}; источник: ${a.settings.decision_source === 'threshold' ? 'расчет по порогу' : 'решения из CSV'}.</p></section><div class="chart-grid"><section class="panel"><div id="hist" class="chart"></div></section><section class="panel"><div id="groups-chart" class="chart"></div></section></div><section class="panel"><h2>Метрики качества и справедливости</h2>${table(['Показатель', 'Значение'], Object.entries(metrics).map(([k, v]) => [esc(names[k] || k), fmt(v)]))}${c ? `<h3 style="margin-top:20px">Матрица ошибок</h3>${table(['Факт / прогноз', '0', '1'], [['0', c.tn, c.fp], ['1', c.fn, c.tp]])}` : ''}</section><section class="panel"><h2>Группы</h2>${table(['Группа', 'N', 'Известные решения', 'Исходы + решения', 'Одобрения', 'TPR', 'FPR', 'В сравнении'], r.groups.map(g => [esc(g.group), g.n, g.decision_n, g.known_n, pct(g.approval_rate), pct(g.tpr), pct(g.fpr), g.eligible ? 'Да' : 'Нет']))}<p class="form-note">Групповые TPR/FPR всегда относятся к одобрению и погашению, независимо от целевого события метрик качества.</p></section><section class="panel"><h2>Устойчивость</h2>${Object.keys(r.stability).length ? table(['Метрика', 'База', 'Текущая', 'Δ'], Object.entries(r.stability).map(([k, v]) => [esc(names[k] || k), fmt(v.previous), fmt(v.current), fmt(v.delta)])) : 'Базовая проверка не выбрана.'}</section><section class="panel"><h2>Объяснимость SHAP</h2>${r.explanation.available ? '<div id="shap-chart" class="chart"></div><p class="form-note">Среднее абсолютное влияние признаков в log-odds дефолта. Не доказывает причинность.</p>' : `<p>${esc(r.explanation.reason)}</p>`}</section><section class="panel"><h2>Выявленные риски и рекомендации</h2>${r.findings.length ? r.findings.map(f => `<div class="finding ${esc(f.severity)}"><strong>${esc(f.criterion)} · ${esc(risks[f.severity])}</strong><p>${esc(f.description)}</p><p>${esc(f.recommendation)}</p></div>`).join('') : 'Превышения рассчитанных порогов не обнаружены.'}<h3>Ограничения интерпретации</h3><ul class="limits">${r.limits.map(l => `<li>${esc(l)}</li>`).join('')}</ul><h3>Заключение валидатора</h3><p>${esc(a.conclusion || 'Не заполнено')}</p></section>`; plot('hist', [{ type: 'bar', x: r.histogram.labels, y: r.histogram.counts }], 'Распределение вероятностей дефолта'); plot('groups-chart', ['approval_rate', 'tpr', 'fpr'].map(k => ({ type: 'bar', name: names[k], x: r.groups.map(g => g.group), y: r.groups.map(g => g[k]) })), 'Сравнение групп', { barmode: 'group', yaxis: { range: [0, 1] } }); if (r.explanation.available)
    plot('shap-chart', [{ type: 'bar', orientation: 'h', x: r.explanation.importance.map(x => x.value), y: r.explanation.importance.map(x => x.feature) }], 'Среднее |SHAP|', { margin: { l: 165, r: 20, t: 45, b: 50 } }); }
async function reportsPage() { const items = await api('/reports'); $('content').innerHTML = head('Отчеты', 'Сохраненные самостоятельные HTML-отчеты') + `<section class="panel">${table(['Название', 'Проверка', 'Дата', 'Действия'], items.map(r => [esc(r.title), `#${r.audit_id}`, esc(date(r.generated_at)), `<a href="/api/reports/${r.id}/download">Скачать HTML</a> ` + (canWrite() ? btn('Переименовать', 'edit-report', r.id) : '') + (isAdmin() ? btn('Удалить', 'delete-reports', r.id, 'danger small') : '')]))}</section>`; }
async function usersPage() { const items = await api('/users'); $('content').innerHTML = head('Пользователи', 'Управление ролями и доступом', btn('Добавить', 'add-user', '', '')) + `<section class="panel">${table(['Имя', 'Email', 'Роль', 'Статус', 'Действия'], items.map(u => [esc(u.full_name), esc(u.email), esc(roles[u.role]), u.active ? 'Активен' : 'Отключен', btn('Изменить', 'edit-user', u.id) + (u.id !== user.id ? btn('Отключить', 'delete-users', u.id, 'danger small') : '')]))}</section>`; }
async function logsPage() { const items = await api('/logs'); $('content').innerHTML = head('Журнал действий', 'История операций пользователей') + `<section class="panel">${table(['Время', 'Пользователь ID', 'Операция', 'Сущность', 'ID'], items.map(l => [esc(date(l.created_at)), esc(l.user_id), esc(l.action), esc(l.entity), esc(l.entity_id)]))}</section>`; }
const roleOptions = selected => Object.entries(roles).map(([k, v]) => `<option value="${k}" ${k === selected ? 'selected' : ''}>${esc(v)}</option>`).join('');
async function action(name, id) {
    if (['new', 'audits'].includes(name))
        return navigate(name);
    if (name === 'detail')
        return detail(id);
    if (name.startsWith('delete-')) {
        if (confirm('Подтвердите удаление или деактивацию. Связанные записи могут препятствовать удалению.')) {
            await api('/' + name.slice(7) + '/' + id, 'DELETE');
            await navigate(page);
        }
        return;
    }
    if (name === 'add-model')
        return modal('Новая модель', field('name', 'Название', '', 'text', 'required') + field('version', 'Версия', '', 'text', 'required') + textArea('description', 'Описание') + textArea('artifact', 'Параметры модели JSON (необязательно)'), d => { d.artifact = d.artifact.trim() ? JSON.parse(d.artifact) : null; return api('/models', 'POST', d); });
    if (name === 'edit-model') {
        const m = registry.models.find(x => x.id === id);
        return modal('Описание модели', textArea('description', 'Описание', m.description), d => api('/models/' + id, 'PATCH', d));
    }
    if (name === 'upload')
        return modal('Загрузка CSV', selectField('model_id', 'Модель', options(registry.models, m => m.name + ' / ' + m.version), 'required') + field('file', 'Файл CSV', '', 'file', 'accept=".csv" required') + '<p class="form-note">До 5 МБ и 20 000 строк, UTF-8. Только обезличенные данные.</p>', (_, f) => api('/datasets', 'POST', f));
    if (name === 'edit-dataset')
        return modal('Переименовать выборку', field('title', 'Название', datasetName(id), 'text', 'required'), d => api('/datasets/' + id, 'PATCH', d));
    if (name === 'report')
        return modal('Сформировать отчет', field('title', 'Название', 'Отчет по проверке ' + id, 'text', 'required'), async d => { await api('/audits/' + id + '/reports', 'POST', d); page = 'reports'; });
    if (name === 'conclusion') {
        const a = await api('/audits/' + id);
        return modal('Заключение валидатора', field('title', 'Название', a.title, 'text', 'required') + textArea('conclusion', 'Заключение', a.conclusion), d => api('/audits/' + id, 'PATCH', d));
    }
    if (name === 'edit-report') {
        const r = (await api('/reports')).find(x => x.id === id);
        return modal('Переименовать отчет', field('title', 'Название', r.title, 'text', 'required'), d => api('/reports/' + id, 'PATCH', d));
    }
    if (name === 'add-user')
        return modal('Новый пользователь', field('full_name', 'Имя', '', 'text', 'required') + field('email', 'Email', '', 'email', 'required') + field('password', 'Пароль', '', 'password', 'required minlength="12"') + selectField('role', 'Роль', roleOptions('analyst')), d => api('/users', 'POST', d));
    if (name === 'edit-user') {
        const u = (await api('/users')).find(x => x.id === id);
        return modal('Изменить пользователя', field('full_name', 'Имя', u.full_name, 'text', 'required') + selectField('role', 'Роль', roleOptions(u.role)) + selectField('active', 'Статус', `<option value="true" ${u.active ? 'selected' : ''}>Активен</option><option value="false" ${!u.active ? 'selected' : ''}>Отключен</option>`) + field('password', 'Новый пароль (необязательно)', '', 'password', 'minlength="12"'), d => { d.active = d.active === 'true'; d.password = d.password || null; return api('/users/' + id, 'PATCH', d); });
    }
}
$('content').addEventListener('click', e => { const b = e.target.closest('[data-action]'); if (b) {
    b.disabled = true;
    action(b.dataset.action, Number(b.dataset.id)).catch(err => notice(err.message)).finally(() => b.disabled = false);
} });
$('navigation').addEventListener('click', e => { const b = e.target.closest('[data-page]'); if (b)
    navigate(b.dataset.page); });
function showWorkspace() { $('login').hidden = true; $('workspace').hidden = false; $('identity').textContent = user.full_name + '\n' + roles[user.role]; document.querySelectorAll('[data-admin]').forEach(x => x.hidden = !isAdmin()); document.querySelectorAll('[data-write]').forEach(x => x.hidden = !canWrite()); navigate('dashboard'); }
$('login-form').onsubmit = async (e) => { e.preventDefault(); const b = e.submitter; b.disabled = true; try {
    user = await api('/login', 'POST', Object.fromEntries(new FormData(e.target)));
    e.target.reset();
    $('login-error').textContent = '';
    showWorkspace();
}
catch (err) {
    $('login-error').textContent = err.message;
}
finally {
    b.disabled = false;
} };
$('logout').onclick = async () => { try {
    await api('/logout', 'POST');
    location.reload();
}
catch (err) {
    notice(err.message);
} };
api('/me').then(u => { user = u; showWorkspace(); }).catch(() => { });
