'use strict';
// ищем элемент по идентификатору после загрузки разметки страницы
const $ = id => document.getElementById(id);
// подписи для меню, таблиц и карточек сопоставляем с кодами, которые возвращает API
const roles = { admin: 'Администратор', analyst: 'Риск-аналитик', validator: 'Специалист по валидации', manager: 'Руководитель' };
const risks = { high: 'Высокий', medium: 'Средний', low: 'Низкий', insufficient: 'Недостаточно данных' };
const statuses = {pending:'Ожидает',running:'Выполняется',completed:'Завершена',failed:'Ошибка'};
const completeness = {complete:'Полный',partial:'Частичный',insufficient:'Недостаточно данных'};
const dimensions = {errors:'Последствия ошибок',fairness:'Справедливость',stability:'Устойчивость',explainability:'Объяснимость'};
const names = { false_approval:'Ошибочные одобрения', psi:'PSI', roc_auc: 'ROC-AUC', precision: 'Точность (precision)', recall: 'Полнота (recall)', f1: 'F1', tpr: 'TPR', fpr: 'FPR', false_denial: 'Ложные отказы', dp_difference: 'Разница долей одобрения (DP)', eo_difference: 'Разница частот ошибок (EO)', tpr_gap: 'Разница TPR', fpr_gap: 'Разница FPR', mean_score: 'Средний риск дефолта', approval_rate: 'Доля одобрений' };
// при переходе между разделами сохраняем профиль пользователя и общий список записей
let user = null, page = 'dashboard';
let registry = { models: [], datasets: [], audits: [] };
// экранируем текст перед вставкой в HTML, чтобы названия и комментарии оставались текстом
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
// показываем три знака после запятой, а для отсутствующего значения оставляем прочерк
const fmt = value => value == null ? '—' : Number(value).toFixed(3);
// переводим долю в проценты и отличаем нулевое значение от пропуска
const pct = value => value == null ? '—' : (value * 100).toFixed(1) + '%';
// для дат без явного часового пояса используем UTC, как при записи в базу
const parseDate = value => new Date(value.endsWith('Z') || /[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z');
// в таблицах показываем дату и время по часовому поясу браузера
const date = value => value ? parseDate(value).toLocaleString('ru-RU') : '—';
// для фильтра истории собираем местную дату в таком же формате, как у поля календаря
function localDateKey(value) {
    const time = parseDate(value);
    const year = String(time.getFullYear()).padStart(4, '0');
    const month = String(time.getMonth() + 1).padStart(2, '0');
    const day = String(time.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
}
// руководителю скрываем действия по созданию и редактированию моделей и выборок
const canWrite = () => user.role !== 'manager';
// права администратора управляют видимостью разделов настроек, пользователей и журнала
const isAdmin = () => user.role === 'admin';
// код риска определяет цвет метки, а словарь даёт подпись на русском языке
const risk = value => `<span class="risk ${esc(value)}">${esc(risks[value] || value)}</span>`;
// все обращения к API проходят через общий обработчик запросов и ошибок
async function api(path, method = 'GET', body = null) {
    const headers = { 'X-Requested-With': 'ScoringAudit' };
    // при отправке файла браузер сам задаёт границы частей формы, остальные данные передаём в JSON
    if (body && !(body instanceof FormData)) {
        headers['Content-Type'] = 'application/json';
        body = JSON.stringify(body);
    }
    const res = await fetch('/api' + path, { method, headers, body });
    if (!res.ok) {
        const data = await res.json().catch(() => ({ detail: res.statusText }));
        const detail = data.detail;
        // если ошибок проверки несколько, выводим каждую вместе с именем поля
        throw new Error(Array.isArray(detail) ? detail.map(x => `${x.loc.join('.')}: ${x.msg}`).join('\n') : detail || 'Ошибка запроса');
    }
    return res.json();
}
// сообщение об успехе или ошибке выводим над содержимым текущего раздела
function notice(message, success = false) { $('notice').hidden = !message; $('notice').textContent = message; $('notice').className = success ? 'success' : ''; }
// в шапке раздела рядом с названием размещаем доступные пользователю действия
function head(title, description, actions = '') { return `<div class="page-head"><div><h1>${esc(title)}</h1>${description ? `<p>${esc(description)}</p>` : ''}</div><div class="actions">${actions}</div></div>`; }
// в атрибутах кнопки сохраняем название действия и номер связанной записи
function btn(label, action, id = '', cls = 'secondary small') { return `<button class="${cls}" data-action="${esc(action)}" data-id="${esc(id)}">${esc(label)}</button>`; }
// строки могут содержать готовую разметку кнопок, поэтому текст ячеек экранируем до сборки таблицы
function table(headers, rows) { return `<div class="table-wrap"><table><thead><tr>${headers.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.length ? rows.map(r => `<tr>${r.map(x => `<td>${x}</td>`).join('')}</tr>`).join('') : `<tr><td colspan="${headers.length}">Нет записей</td></tr>`}</tbody></table></div>`; }
// каждая пара из названия и значения становится отдельной карточкой показателя
function cards(items) { return `<div class="cards">${items.map(([name, value]) => `<div class="card"><span>${esc(name)}</span><strong>${esc(value)}</strong></div>`).join('')}</div>`; }
// в истории выводим название и версию модели, а если запись недоступна, оставляем её номер
function modelName(id) { const m = registry.models.find(x => x.id === id); return m ? `${m.name} / ${m.version}` : `#${id}`; }
// по номеру выборки находим имя файла в уже загруженном списке
function datasetName(id) { return registry.datasets.find(x => x.id === id)?.filename || `#${id}`; }
// в списке выбора показываем подписи, а на сервер отправляем идентификаторы
function options(items, label, selected = null) { return items.map(x => `<option value="${esc(x.id)}" ${x.id === selected ? 'selected' : ''}>${esc(label(x))}</option>`).join(''); }
// для разных типов полей добавляем свои ограничения длины, диапазона и обязательности
function field(name, label, value = '', type = 'text', extra = '') { return `<label>${esc(label)}<input name="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`; }
// многострочный ввод используем для описания модели, параметров и заключения
function textArea(name, label, value = '') { return `<label>${esc(label)}<textarea name="${name}">${esc(value)}</textarea></label>`; }
// передаём готовые варианты в поле с одиночным или множественным выбором
function selectField(name, label, html, extra = '') { return `<label>${esc(label)}<select name="${name}" ${extra}>${html}</select></label>`; }
// общая форма диалога вызывает обработчик выбранного действия и закрывается после успешного сохранения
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
// при отмене закрываем диалог без отправки формы
$('modal-cancel').onclick = () => $('modal').close();
// модели, выборки и проверки загружаем параллельно, чтобы связать записи по номерам
async function loadRegistry() { const [models, datasets, audits] = await Promise.all(['/models', '/datasets', '/audits'].map(p => api(p))); registry = { models, datasets, audits }; }
// для незавершённых проверок показываем статус и оставляем уровень риска пустым
function auditRows(items) { return items.map(a => [esc(a.title), esc(modelName(a.model_id)), esc(datasetName(a.dataset_id)), a.status === 'completed' ? risk(a.result.risk) : '—', esc(date(a.finished_at || a.started_at)), esc(statuses[a.status] || a.status), `<div class="table-actions">${btn('Открыть', 'detail', a.id)}${isAdmin() ? btn('Удалить', 'delete-audits', a.id, 'quiet-danger small') : ''}</div>`]); }
// одинаковую таблицу проверок используем на странице обзора и в истории
function history(items) { return table(['Проверка', 'Модель', 'Выборка', 'Риск', 'Дата', 'Статус', 'Действия'], auditRows(items)); }
// при смене раздела обновляем меню и списки данных, затем вызываем нужную функцию отрисовки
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
// для сводки выбираем последнюю завершённую проверку, даже если есть более свежие ошибки
function dashboard() {
    const completed = registry.audits.filter(a=>a.status==='completed');
    const latest = completed[0];
    const statistics = cards([['Версии моделей',registry.models.length],['Наборы данных',registry.datasets.length],['Проверки',registry.audits.length],['Высокий риск',completed.filter(a=>a.result.risk==='high').length]]);
    const latestPanel = latest ? `<section class="panel"><h2>Последняя проверка · ${esc(latest.title)}</h2>${risk(latest.result.risk)}
        ${cards([['ROC-AUC',fmt(latest.result.quality.roc_auc)],['Одобрения',pct(latest.result.approval_rate)],['Разница одобрений',pct(latest.result.fairness.dp_difference)]])}
        <div id="trend" class="chart"></div><p class="form-note">Динамика описательная: проверки могут использовать разные выборки и настройки.</p></section>` : '';
    $('content').innerHTML = head('Обзор','',canWrite()?btn('Новая проверка','new','',''):'')+statistics+latestPanel+`<section class="panel"><h2>Последние проверки</h2>${history(registry.audits.slice(0,5))}</section>`;
    if (latest) {
        // для графика разворачиваем копию списка, сохраняя исходный порядок истории
        const ordered = [...completed].reverse();
        const series = [
            ['ROC-AUC',a=>a.result.quality.roc_auc],['Одобрения',a=>a.result.approval_rate],
            ['Ложные отказы',a=>a.result.quality.false_denial],['Разница одобрений (DP)',a=>a.result.fairness.dp_difference]
        ];
        plot('trend',series.map(([name,value])=>({x:ordered.map(a=>`#${a.id}`),y:ordered.map(value),text:ordered.map(a=>esc(a.title)),hovertemplate:'%{text}<br>%{y:.3f}',type:'scatter',mode:'lines+markers',name})), 'Динамика основных метрик',{yaxis:{range:[0,1]},legend:{orientation:'h',y:-.25}});
    }
}
// в реестре выводим версии моделей и доступные для текущей роли действия
function modelsPage() { $('content').innerHTML = head('Реестр моделей', 'Версионирование и описание проверяемых алгоритмов', canWrite() ? btn('Добавить модель', 'add-model', '', '') : '') + `<section class="panel">${table(['Название', 'Версия', 'Описание', 'Дата', 'Действия'], registry.models.map(m => [esc(m.name), esc(m.version), esc(m.description), esc(date(m.created_at)), (canWrite() ? btn('Изменить', 'edit-model', m.id) : '') + (isAdmin() ? btn('Удалить', 'delete-models', m.id, 'danger small') : '')]))}</section>`; }
// в списке файлов показываем связь каждой выборки с её моделью
function datasetsPage() { $('content').innerHTML = head('Наборы данных', 'Обезличенные CSV и метаданные выборок', canWrite() ? btn('Загрузить CSV', 'upload', '', '') : '') + `<section class="panel"><p class="form-note">Обязательные столбцы: external_key, score (вероятность дефолта от 0 до 1). Дополнительно: decision (1 = одобрение), actual_default (1 = дефолт), group_label и числовые feature_*. Не загружайте персональные данные.</p>${table(['Файл', 'Модель', 'Строки', 'Дата', 'Действия'], registry.datasets.map(d => [esc(d.filename), esc(modelName(d.model_id)), d.row_count, esc(date(d.uploaded_at)), (canWrite() ? btn('Переименовать', 'edit-dataset', d.id) : '') + (isAdmin() ? btn('Удалить', 'delete-datasets', d.id, 'danger small') : '')]))}</section>`; }
// историю можно отбирать сразу по модели, статусу и диапазону дат
function auditsPage() {
    $('content').innerHTML = head('История проверок', 'Фильтрация результатов по модели, дате и статусу') + `<section class="panel">
        <div class="filters">
            ${selectField('model', 'Модель', '<option value="">Все</option>' + options(registry.models, m => m.name + ' / ' + m.version))}
            ${field('from', 'Дата с', '', 'date')}
            ${field('to', 'Дата по', '', 'date')}
            ${selectField('status', 'Статус', '<option value="">Все</option><option value="pending">Ожидает</option><option value="running">Выполняется</option><option value="completed">Завершена</option><option value="failed">Ошибка</option>')}
        </div><div id="history"></div></section>`;
    const filters = $('content').querySelector('.filters');
    // значения фильтров берём из текущей формы истории
    const value = name => filters.querySelector(`[name=${name}]`).value;
    // при изменении фильтра обновляем только таблицу без повторного запроса к серверу
    const filter = () => {
        const model = value('model');
        const from = value('from');
        const to = value('to');
        const status = value('status');
        // обе границы периода включаем в выборку, для незавершённых проверок используем дату начала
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
// новую проверку заполняем настройками сервера, для сравнения предлагаем завершённые проверки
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
    // после смены выборки запрашиваем только те группы, которые есть в выбранном файле
    const refreshGroups = async () => {
        const dataset = form.elements.namedItem('dataset_id').value;
        if (!dataset) return;
        const groups = await api('/datasets/'+dataset+'/groups');
        form.elements.namedItem('groups').innerHTML = groups.map(group=>`<option value="${esc(group)}">${esc(group)}</option>`).join('');
    };
    // при ошибке загрузки групп оставляем пользователя в форме и показываем причину
    form.elements.namedItem('dataset_id').onchange = () => refreshGroups().catch(error=>notice(error.message));
    await refreshGroups();
    // блокируем повторную отправку до завершения запроса, затем открываем результат по его номеру
    form.onsubmit = async event => {
        event.preventDefault();
        const button = event.submitter;
        button.disabled = true;
        try {
            const data = Object.fromEntries(new FormData(form));
            // форма возвращает строки, а сервер ожидает числа и отдельный список выбранных групп
            for (const key of ['dataset_id',...settingFields.map(([name])=>name)]) data[key] = Number(data[key]);
            data.baseline_id = data.baseline_id ? Number(data.baseline_id) : null;
            data.groups = [...form.elements.namedItem('groups').selectedOptions].map(option=>option.value);
            const audit = await api('/audits','POST',data);
            await detail(audit.id);
        } catch (error) { notice(error.message); }
        finally { button.disabled = false; }
    };
}
// используем общую тему графиков и разрешаем переопределять оси и отступы для каждого рисунка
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
// ссылку на скачивание строим по номеру отчёта, а не по номеру проверки
async function reportsPage() { const items = await api('/reports'); $('content').innerHTML = head('Отчеты', 'Сохраненные самостоятельные HTML-отчеты') + `<section class="panel">${table(['Название', 'Проверка', 'Дата', 'Действия'], items.map(r => [esc(r.title), `#${r.audit_id}`, esc(date(r.generated_at)), `<a href="/api/reports/${r.id}/download">Скачать HTML</a> ` + (canWrite() ? btn('Переименовать', 'edit-report', r.id) : '') + (isAdmin() ? btn('Удалить', 'delete-reports', r.id, 'danger small') : '')]))}</section>`; }
// в разделе пользователей администратор видит роли и состояние учётных записей
async function usersPage() { const items = await api('/users'); $('content').innerHTML = head('Пользователи', 'Управление ролями и доступом', btn('Добавить', 'add-user', '', '')) + `<section class="panel">${table(['Имя', 'Email', 'Роль', 'Статус', 'Действия'], items.map(u => [esc(u.full_name), esc(u.email), esc(roles[u.role]), u.active ? 'Активен' : 'Отключен', btn('Изменить', 'edit-user', u.id) + (u.id !== user.id ? btn('Отключить', 'delete-users', u.id, 'danger small') : '')]))}</section>`; }
// преобразуем служебные коды событий и объектов в подписи для журнала
const logActions = {login:'Вход',logout:'Выход',create:'Создание',update:'Изменение',delete:'Удаление',deactivate:'Отключение',upload:'Загрузка',rename:'Переименование',run:'Запуск проверки',run_failed:'Ошибка проверки',conclusion:'Сохранение заключения',generate:'Формирование отчёта',download:'Скачивание'};
const logEntities = {users:'Пользователи',models:'Модели',datasets:'Наборы данных',audits:'Проверки',reports:'Отчёты',system_settings:'Настройки'};
// связываем время события с пользователем, действием и номером объекта
async function logsPage() { const items = await api('/logs'); $('content').innerHTML = head('Журнал действий', '') + `<section class="panel">${table(['Время', 'ID пользователя', 'Операция', 'Объект', 'ID объекта'], items.map(l => [esc(date(l.created_at)), esc(l.user_id), esc(logActions[l.action] || l.action), esc(logEntities[l.entity] || l.entity), esc(l.entity_id)]))}</section>`; }
// при редактировании профиля отмечаем текущую роль в списке доступных ролей
const roleOptions = selected => Object.entries(roles).map(([k, v]) => `<option value="${k}" ${k === selected ? 'selected' : ''}>${esc(v)}</option>`).join('');
// по имени действия выбираем переход, запрос к серверу или форму редактирования
async function action(name, id) {
    if (['new', 'audits'].includes(name))
        return navigate(name);
    if (name === 'detail')
        return detail(id);
    // перед удалением записи или отключением пользователя запрашиваем подтверждение
    if (name.startsWith('delete-')) {
        if (confirm('Подтвердите удаление или деактивацию. Связанные записи могут препятствовать удалению.')) {
            await api('/' + name.slice(7) + '/' + id, 'DELETE');
            await navigate(page);
        }
        return;
    }
    // разбираем параметры модели как JSON только при заполненном поле
    if (name === 'add-model')
        return modal('Новая модель', field('name', 'Название', '', 'text', 'required') + field('version', 'Версия', '', 'text', 'required') + textArea('description', 'Описание') + textArea('artifact', 'Параметры модели JSON (необязательно)'), d => { d.artifact = d.artifact.trim() ? JSON.parse(d.artifact) : null; return api('/models', 'POST', d); });
    if (name === 'edit-model') {
        const m = registry.models.find(x => x.id === id);
        return modal('Описание модели', textArea('description', 'Описание', m.description), d => api('/models/' + id, 'PATCH', d));
    }
    // отправляем файл вместе с выбранным номером модели в исходной форме
    if (name === 'upload')
        return modal('Загрузка CSV', selectField('model_id', 'Модель', options(registry.models, m => m.name + ' / ' + m.version), 'required') + field('file', 'Файл CSV', '', 'file', 'accept=".csv" required') + '<p class="form-note">До 5 МБ и 20 000 строк, UTF-8. Только обезличенные данные.</p>', (_, f) => api('/datasets', 'POST', f));
    if (name === 'edit-dataset')
        return modal('Переименовать выборку', field('title', 'Название', datasetName(id), 'text', 'required'), d => api('/datasets/' + id, 'PATCH', d));
    if (name === 'report')
        return modal('Сформировать отчет', field('title', 'Название', 'Отчет по проверке ' + id, 'text', 'required'), async d => { await api('/audits/' + id + '/reports', 'POST', d); page = 'reports'; });
    // для заключения запрашиваем актуальные данные проверки перед открытием диалога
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
    // пустое поле нового пароля означает, что прежний пароль нужно сохранить
    if (name === 'edit-user') {
        const u = (await api('/users')).find(x => x.id === id);
        return modal('Изменить пользователя', field('full_name', 'Имя', u.full_name, 'text', 'required') + selectField('role', 'Роль', roleOptions(u.role)) + selectField('active', 'Статус', `<option value="true" ${u.active ? 'selected' : ''}>Активен</option><option value="false" ${!u.active ? 'selected' : ''}>Отключен</option>`) + field('password', 'Новый пароль (необязательно)', '', 'password', 'minlength="12"'), d => { d.active = d.active === 'true'; d.password = d.password || null; return api('/users/' + id, 'PATCH', d); });
    }
}
// один обработчик обслуживает и те кнопки, которые появились после обновления раздела
$('content').addEventListener('click', e => { const b = e.target.closest('[data-action]'); if (b) {
    b.disabled = true;
    action(b.dataset.action, Number(b.dataset.id)).catch(err => notice(err.message)).finally(() => b.disabled = false);
} });
// по атрибуту пункта меню определяем раздел для перехода
$('navigation').addEventListener('click', e => { const b = e.target.closest('[data-page]'); if (b)
    navigate(b.dataset.page); });
// после входа показываем профиль и доступные разделы, права на запросы отдельно проверяет сервер
function showWorkspace() {
    $('login').hidden = true;
    $('workspace').hidden = false;
    $('identity').textContent = user.full_name + '\n' + roles[user.role];
    document.querySelectorAll('[data-admin]').forEach(x => x.hidden = !isAdmin());
    document.querySelectorAll('[data-write]').forEach(x => x.hidden = !canWrite());
    navigate('dashboard');
}
// после успешного входа очищаем поля формы и открываем рабочую область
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
// после выхода удаляем из памяти браузера профиль и загруженные списки текущего пользователя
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
// при открытии страницы пробуем восстановить сессию, иначе остаётся видна форма входа
api('/me').then(u => { user = u; showWorkspace(); }).catch(() => { });
