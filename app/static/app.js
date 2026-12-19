'use strict';
const $ = id => document.getElementById(id);
const roles = { admin: 'Администратор', analyst: 'Риск-аналитик', validator: 'Специалист по валидации', manager: 'Руководитель' };
const risks = { high: 'Высокий', medium: 'Средний', low: 'Низкий', insufficient: 'Недостаточно данных' };
const statuses = {pending:'Ожидает',running:'Выполняется',completed:'Завершена',failed:'Ошибка'};
const completeness = {complete:'Полный',partial:'Частичный',insufficient:'Недостаточно данных'};
const dimensions = {errors:'Последствия ошибок',fairness:'Справедливость',stability:'Устойчивость',explainability:'Объяснимость'};
const names = { false_approval:'Ошибочные одобрения', psi:'PSI', roc_auc: 'ROC-AUC', precision: 'Точность (precision)', recall: 'Полнота (recall)', f1: 'F1', tpr: 'TPR', fpr: 'FPR', false_denial: 'Ложные отказы', dp_difference: 'Разница долей одобрения (DP)', eo_difference: 'Разница частот ошибок (EO)', tpr_gap: 'Разница TPR', fpr_gap: 'Разница FPR', mean_score: 'Средний риск дефолта', approval_rate: 'Доля одобрений' };
let user = null, page = 'dashboard';
let registry = { models: [], datasets: [], audits: [] };
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = value => value == null ? '—' : Number(value).toFixed(3);
const pct = value => value == null ? '—' : (value * 100).toFixed(1) + '%';
const parseDate = value => new Date(value.endsWith('Z') || /[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z');
const date = value => value ? parseDate(value).toLocaleString('ru-RU') : '—';
function localDateKey(value) {
    const time = parseDate(value);
    const year = String(time.getFullYear()).padStart(4, '0');
    const month = String(time.getMonth() + 1).padStart(2, '0');
    const day = String(time.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
}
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
function head(title, description, actions = '') { return `<div class="page-head"><div><h1>${esc(title)}</h1>${description ? `<p>${esc(description)}</p>` : ''}</div><div class="actions">${actions}</div></div>`; }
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
function auditRows(items) { return items.map(a => [esc(a.title), esc(modelName(a.model_id)), esc(datasetName(a.dataset_id)), a.status === 'completed' ? risk(a.result.risk) : '—', esc(date(a.finished_at || a.started_at)), esc(statuses[a.status] || a.status), `<div class="table-actions">${btn('Открыть', 'detail', a.id)}${isAdmin() ? btn('Удалить', 'delete-audits', a.id, 'quiet-danger small') : ''}</div>`]); }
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
    else if (next === 'settings')
        await settingsPage();
    else if (next === 'logs')
        await logsPage();
}
catch (e) {
    notice(e.message);
    $('content').innerHTML = '';
} }
function dashboard() {
    const completed = registry.audits.filter(a=>a.status==='completed');
    const latest = completed[0];
    const statistics = cards([['Версии моделей',registry.models.length],['Наборы данных',registry.datasets.length],['Проверки',registry.audits.length],['Высокий риск',completed.filter(a=>a.result.risk==='high').length]]);
    const latestPanel = latest ? `<section class="panel"><h2>Последняя проверка · ${esc(latest.title)}</h2>${risk(latest.result.risk)}
        ${cards([['ROC-AUC',fmt(latest.result.quality.roc_auc)],['Одобрения',pct(latest.result.approval_rate)],['Разница одобрений',pct(latest.result.fairness.dp_difference)]])}
        <div id="trend" class="chart"></div><p class="form-note">Динамика описательная: проверки могут использовать разные выборки и настройки.</p></section>` : '';
    $('content').innerHTML = head('Обзор','',canWrite()?btn('Новая проверка','new','',''):'')+statistics+latestPanel+`<section class="panel"><h2>Последние проверки</h2>${history(registry.audits.slice(0,5))}</section>`;
    if (latest) {
        const ordered = [...completed].reverse();
        const series = [
            ['ROC-AUC',a=>a.result.quality.roc_auc],['Одобрения',a=>a.result.approval_rate],
            ['Ложные отказы',a=>a.result.quality.false_denial],['Разница одобрений (DP)',a=>a.result.fairness.dp_difference]
        ];
        plot('trend',series.map(([name,value])=>({x:ordered.map(a=>`#${a.id}`),y:ordered.map(value),text:ordered.map(a=>esc(a.title)),hovertemplate:'%{text}<br>%{y:.3f}',type:'scatter',mode:'lines+markers',name})), 'Динамика основных метрик',{yaxis:{range:[0,1]},legend:{orientation:'h',y:-.25}});
    }
}
function modelsPage() { $('content').innerHTML = head('Реестр моделей', 'Версионирование и описание проверяемых алгоритмов', canWrite() ? btn('Добавить модель', 'add-model', '', '') : '') + `<section class="panel">${table(['Название', 'Версия', 'Описание', 'Дата', 'Действия'], registry.models.map(m => [esc(m.name), esc(m.version), esc(m.description), esc(date(m.created_at)), (canWrite() ? btn('Изменить', 'edit-model', m.id) : '') + (isAdmin() ? btn('Удалить', 'delete-models', m.id, 'danger small') : '')]))}</section>`; }
function datasetsPage() { $('content').innerHTML = head('Наборы данных', 'Обезличенные CSV и метаданные выборок', canWrite() ? btn('Загрузить CSV', 'upload', '', '') : '') + `<section class="panel"><p class="form-note">Обязательные столбцы: external_key, score (вероятность дефолта от 0 до 1). Дополнительно: decision (1 = одобрение), actual_default (1 = дефолт), group_label и числовые feature_*. Не загружайте персональные данные.</p>${table(['Файл', 'Модель', 'Строки', 'Дата', 'Действия'], registry.datasets.map(d => [esc(d.filename), esc(modelName(d.model_id)), d.row_count, esc(date(d.uploaded_at)), (canWrite() ? btn('Переименовать', 'edit-dataset', d.id) : '') + (isAdmin() ? btn('Удалить', 'delete-datasets', d.id, 'danger small') : '')]))}</section>`; }
function auditsPage() {
    $('content').innerHTML = head('История проверок', 'Фильтрация результатов по модели, дате и статусу') + `<section class="panel">
        <div class="filters">
            ${selectField('model', 'Модель', '<option value="">Все</option>' + options(registry.models, m => m.name + ' / ' + m.version))}
            ${field('from', 'Дата с', '', 'date')}
            ${field('to', 'Дата по', '', 'date')}
            ${selectField('status', 'Статус', '<option value="">Все</option><option value="pending">Ожидает</option><option value="running">Выполняется</option><option value="completed">Завершена</option><option value="failed">Ошибка</option>')}
        </div><div id="history"></div></section>`;
    const filters = $('content').querySelector('.filters');
    const value = name => filters.querySelector(`[name=${name}]`).value;
    const filter = () => {
        const model = value('model');
        const from = value('from');
        const to = value('to');
        const status = value('status');
        const matches = registry.audits.filter(audit => {
            const day = localDateKey(audit.finished_at || audit.started_at);
            return (!model || audit.model_id === Number(model)) && (!status || audit.status === status)
                && (!from || day >= from) && (!to || day <= to);
        });
        $('history').innerHTML = history(matches);
    };
    filters.addEventListener('change', filter);
    filter();
}
async function newPage() {
    if (!canWrite()) return;
    const defaults = await api('/settings');
    const finished = registry.audits.filter(a => a.status === 'completed');
    const thresholds = settingFields.filter(([key]) => !['threshold','min_group_size'].includes(key));
    $('content').innerHTML = head('Новая проверка','') + `<form id="audit-form" class="panel">
        <div class="grid audit-fields">
            ${field('title','Название','Новая проверка','text','required maxlength="150"')}
            ${selectField('dataset_id','Выборка',options(registry.datasets,d=>d.filename+' / '+modelName(d.model_id)),'required')}
            ${selectField('baseline_id','Базовая проверка','<option value="">Без сравнения</option>'+options(finished,a=>`${a.title} · ${modelName(a.model_id)} · № ${a.id}`))}
            ${selectField('target','Целевое событие','<option value="repayment">Погашение</option><option value="default">Дефолт</option>')}
            ${selectField('decision_source','Источник решений','<option value="threshold">По порогу</option><option value="recorded">Фактические решения CSV</option>')}
            ${numberField('threshold','Порог вероятности дефолта',defaults.threshold)}
            ${selectField('groups','Группы (пусто = все)','','multiple')}
            ${numberField('min_group_size','Минимум решений в группе',defaults.min_group_size,2,10000,1)}
        </div><h2 style="margin-top:24px">Контрольные значения</h2><div class="grid">
            ${thresholds.map(([key,label,min,max,step])=>numberField(key,label,defaults[key],min,max,step)).join('')}
        </div><p class="form-note">Для сравнения должны совпадать целевое событие, источник решений, порог, группы и минимум решений в группе. Контрольные значения учебные.</p>
        <button ${registry.datasets.length ? '' : 'disabled'}>Запустить анализ</button></form>`;
    const form = $('audit-form');
    form.elements.namedItem('target').value = defaults.target;
    form.elements.namedItem('decision_source').value = defaults.decision_source;
    const refreshGroups = async () => {
        const dataset = form.elements.namedItem('dataset_id').value;
        if (!dataset) return;
        const groups = await api('/datasets/'+dataset+'/groups');
        form.elements.namedItem('groups').innerHTML = groups.map(group=>`<option value="${esc(group)}">${esc(group)}</option>`).join('');
    };
    form.elements.namedItem('dataset_id').onchange = () => refreshGroups().catch(error=>notice(error.message));
    await refreshGroups();
    form.onsubmit = async event => {
        event.preventDefault();
        const button = event.submitter;
        button.disabled = true;
        try {
            const data = Object.fromEntries(new FormData(form));
            for (const key of ['dataset_id',...settingFields.map(([name])=>name)]) data[key] = Number(data[key]);
            data.baseline_id = data.baseline_id ? Number(data.baseline_id) : null;
            data.groups = [...form.elements.namedItem('groups').selectedOptions].map(option=>option.value);
            const audit = await api('/audits','POST',data);
            await detail(audit.id);
        } catch (error) { notice(error.message); }
        finally { button.disabled = false; }
    };
}
function plot(id, traces, title, extra = {}) {
    if (!window.Plotly) return;
    const theme = getComputedStyle(document.documentElement);
    Plotly.newPlot(id, traces, {
        title: { text: title, font: { size: 15 }, x: 0.02, xanchor: 'left' },
        margin: { l: 65, r: 15, t: 45, b: 65 },
        font: { family: 'system-ui', color: theme.getPropertyValue('--ink').trim() },
        paper_bgcolor: '#fff',
        plot_bgcolor: '#fff',
        colorway: [theme.getPropertyValue('--accent').trim(), '#a66c24', '#527b9c', '#513d62'],
        ...extra,
    }, { responsive: true, displaylogo: false });
}
async function reportsPage() { const items = await api('/reports'); $('content').innerHTML = head('Отчеты', 'Сохраненные самостоятельные HTML-отчеты') + `<section class="panel">${table(['Название', 'Проверка', 'Дата', 'Действия'], items.map(r => [esc(r.title), `#${r.audit_id}`, esc(date(r.generated_at)), `<a href="/api/reports/${r.id}/download">Скачать HTML</a> ` + (canWrite() ? btn('Переименовать', 'edit-report', r.id) : '') + (isAdmin() ? btn('Удалить', 'delete-reports', r.id, 'danger small') : '')]))}</section>`; }
async function usersPage() { const items = await api('/users'); $('content').innerHTML = head('Пользователи', 'Управление ролями и доступом', btn('Добавить', 'add-user', '', '')) + `<section class="panel">${table(['Имя', 'Email', 'Роль', 'Статус', 'Действия'], items.map(u => [esc(u.full_name), esc(u.email), esc(roles[u.role]), u.active ? 'Активен' : 'Отключен', btn('Изменить', 'edit-user', u.id) + (u.id !== user.id ? btn('Отключить', 'delete-users', u.id, 'danger small') : '')]))}</section>`; }
const logActions = {login:'Вход',logout:'Выход',create:'Создание',update:'Изменение',delete:'Удаление',deactivate:'Отключение',upload:'Загрузка',rename:'Переименование',run:'Запуск проверки',run_failed:'Ошибка проверки',conclusion:'Сохранение заключения',generate:'Формирование отчёта',download:'Скачивание'};
const logEntities = {users:'Пользователи',models:'Модели',datasets:'Наборы данных',audits:'Проверки',reports:'Отчёты',system_settings:'Настройки'};
async function logsPage() { const items = await api('/logs'); $('content').innerHTML = head('Журнал действий', '') + `<section class="panel">${table(['Время', 'ID пользователя', 'Операция', 'Объект', 'ID объекта'], items.map(l => [esc(date(l.created_at)), esc(l.user_id), esc(logActions[l.action] || l.action), esc(logEntities[l.entity] || l.entity), esc(l.entity_id)]))}</section>`; }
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
function showWorkspace() {
    $('login').hidden = true;
    $('workspace').hidden = false;
    $('identity').textContent = user.full_name + '\n' + roles[user.role];
    document.querySelectorAll('[data-admin]').forEach(x => x.hidden = !isAdmin());
    document.querySelectorAll('[data-write]').forEach(x => x.hidden = !canWrite());
    navigate('dashboard');
}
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
    user = null;
    registry = {models: [], datasets: [], audits: []};
    page = 'dashboard';
    $('content').replaceChildren();
    $('identity').textContent = '';
    $('workspace').hidden = true;
    $('login').hidden = false;
    notice('');
}
catch (err) {
    notice(err.message);
} };
api('/me').then(u => { user = u; showWorkspace(); }).catch(() => { });
