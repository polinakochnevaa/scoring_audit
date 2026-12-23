'use strict';

// сводка показывает риск, полноту данных и настройки на момент запуска проверки
function overviewSection(audit) {
    const r = audit.result;
    const q = r.quality;
    const target = audit.settings.target === 'repayment' ? 'погашение' : 'дефолт';
    const source = audit.settings.decision_source === 'threshold' ? 'расчет по порогу' : 'решения из CSV';
    return `<section class="panel">
        <h2>Диагностическая оценка ${risk(r.risk)}</h2>
        <p>Полнота анализа: <strong>${esc(completeness[r.completeness] || 'Не определена')}</strong></p>
        ${cards([['Заявки',r.n],['ROC-AUC',fmt(q.roc_auc)],['Одобрения',pct(r.approval_rate)],['Ложные отказы',pct(q.false_denial)]])}
        ${profileTable(r)}
        <p class="form-note">Известные исходы: ${r.coverage.outcomes}/${r.n}; известные решения: ${r.coverage.decisions}/${r.n}; совместное покрытие: ${r.coverage.joint}/${r.n}; групповые метки: ${r.coverage.groups}/${r.n}. Движок: ${esc(r.fairness_engine)}.</p>
        <p>Целевое событие: ${target}; порог: ${audit.threshold}; источник: ${source}.</p>
    </section>`;
}
// отделяем матрицу ошибок от показателей, которые можно сравнить с контрольными значениями
function qualitySection(audit) {
    const {quality, fairness} = audit.result;
    const {confusion, ...metrics} = {...quality,...fairness};
    return `<section class="panel"><h2>Метрики качества и справедливости</h2>
        ${table(['Показатель','Значение','Контроль','Интерпретация'],Object.entries(metrics).map(([key,value]) => [
            esc(names[key] || key),fmt(value),metricControl(key,audit.settings),esc(metricMeaning[key] || '')]))}
        ${confusion ? `<h3 style="margin-top:20px">Матрица ошибок</h3>${table(['Факт / прогноз','0','1'],[['0',confusion.tn,confusion.fp],['1',confusion.fn,confusion.tp]])}` : ''}
    </section>`;
}
// показываем и малые группы, отмечая отдельно их участие в сравнении
function groupSection(result) {
    const rows = result.groups.map(g => [esc(g.group),g.n,g.decision_n,g.known_n,g.good_n,g.bad_n,pct(g.approval_rate),pct(g.tpr),pct(g.fpr),g.eligible ? 'Да' : 'Нет']);
    return `<section class="panel"><h2>Группы</h2>
        ${table(['Группа','N','Решения','Исходы + решения','Погашение','Дефолт','Одобрения','TPR','FPR','В сравнении'],rows)}
        <p class="form-note">Групповые TPR/FPR всегда относятся к одобрению и погашению, независимо от целевого события метрик качества.</p>
    </section>`;
}
// рядом с изменениями метрик показываем базовую проверку и предупреждения о сопоставимости
function stabilitySection(audit) {
    const result = audit.result;
    const baseline = registry.audits.find(item => item.id === audit.baseline_id);
    const rows = Object.entries(result.stability).map(([key,value]) => [esc(names[key] || key),fmt(value.previous),fmt(value.current),fmt(value.delta),`≤ ${fmt(key === 'psi' ? audit.settings.max_psi : audit.settings.max_drift)}`]);
    const warnings = (result.comparison_warnings || []).map(w => `<p class="form-note">${esc(w)}</p>`).join('');
    return `<section class="panel"><h2>Устойчивость</h2>
        ${baseline ? `<p>Базовая проверка — ${esc(baseline.title)}</p>` : ''}
        ${rows.length ? table(['Метрика','База','Текущая','Δ','Контроль'],rows) : 'Базовая проверка не выбрана.'}
        <p class="form-note">PSI показывает изменение распределения вероятности дефолта; 0 означает совпадение. Для PSI используется контрольное значение, а не дельта; для остальных — абсолютная дельта.</p>${warnings}
    </section>`;
}
// если объяснение недоступно, вместо пустых графиков выводим причину
function explanationSection(explanation) {
    const charts = '<div id="shap-chart" class="chart"></div><div id="shap-summary" class="chart"></div><div id="shap-local" class="chart"></div>';
    return `<section class="panel"><h2>Объяснимость SHAP</h2>
        ${explanation.available ? `${charts}<p class="form-note">Глобальная важность и знаковые вклады в log-odds дефолта; локальное объяснение первой строки выборки. Наличие объяснения не доказывает справедливость или причинность.</p>` : `<p>${esc(explanation.reason)}</p>`}
    </section>`;
}
// нарушения по дрейфу собираем в отдельную таблицу с общими рекомендациями
function findingsSection(audit) {
    const r = audit.result;
    const drift = r.findings.filter(f => f.criterion.startsWith('Дрейф '));
    const findings = r.findings.filter(f => !f.criterion.startsWith('Дрейф ')).map(f => {
        const label = {'Demographic parity': names.dp_difference, 'Equalized odds': names.eo_difference}[f.criterion] || f.criterion;
        return `<div class="finding ${esc(f.severity)}"><strong>${esc(label)}</strong>${risk(f.severity)}<p>${esc(f.description)}</p><p>${esc(f.recommendation)}</p></div>`;
    }).join('');
    const driftTable = drift.length ? `<h3>Изменения относительно базовой проверки</h3>
        ${table(['Показатель', 'Риск', 'Превышение'],drift.map(f => {
            const key = f.criterion.slice('Дрейф '.length);
            return [esc(names[key] || key), risk(f.severity), esc(f.description)];
        }))}<p class="form-note">${esc([...new Set(drift.map(f => f.recommendation))].join(' '))}</p>` : '';
    // без базовой проверки убираем повторяющиеся сообщения о недоступности дрейфа
    const limits = r.limits.filter(limit => Object.keys(r.stability).length || !limit.startsWith('Дрейф '))
        .map(limit => limit.replace(/^Дрейф (\w+)/, (_, key) => `Изменение показателя «${names[key] || key}»`));
    return `<section class="panel"><h2>Выявленные риски и рекомендации</h2>
        ${findings}${driftTable}${r.findings.length ? '' : '<p>Превышения рассчитанных порогов не обнаружены.</p>'}
        <h3>Ограничения интерпретации</h3><ul class="limits">${limits.map(l => `<li>${esc(l)}</li>`).join('')}</ul>
        <h3>Заключение валидатора</h3><p>${esc(audit.conclusion || 'Не заполнено')}</p>
    </section>`;
}
// строим графики по готовым значениям из сохранённой проверки
function drawAuditCharts(result) {
    plot('hist',[{type:'bar',x:result.histogram.labels,y:result.histogram.counts}],'Распределение вероятностей дефолта');
    const traces = ['approval_rate','tpr','fpr'].map(key => ({type:'bar',name:names[key],x:result.groups.map(g=>g.group),y:result.groups.map(g=>g[key])}));
    plot('groups-chart',traces,'Сравнение групп',{barmode:'group',yaxis:{range:[0,1]}});
    // графики вкладов добавляем только после успешной проверки объяснения на сервере
    if (result.explanation.available) {
        const importance = result.explanation.importance;
        plot('shap-chart',[{type:'bar',orientation:'h',x:importance.map(x=>x.value),y:importance.map(x=>featureLabel(x.feature))}],'Средний абсолютный вклад SHAP',{margin:{l:20,r:20,t:45,b:50},yaxis:{automargin:true,autorange:'reversed'}});
        drawShapDetails(result.explanation);
    }
}
// запрашиваем проверку по номеру и выбираем содержимое страницы по её статусу
async function detail(id) {
    page = 'audits';
    notice('');
    await loadRegistry();
    const audit = await api('/audits/' + id);
    // для незавершённого расчёта или ошибки показываем состояние и возможность обновить страницу
    if (audit.status !== 'completed') {
        $('content').innerHTML = head(audit.title,statuses[audit.status],btn('Назад','audits')+btn('Обновить','detail',id)) + `<section class="panel"><h2>${esc(statuses[audit.status])}</h2><p>${esc(audit.result.error || 'Проверка еще не завершена.')}</p></section>`;
        return;
    }
    // ввод заключения доступен администратору и валидатору
    const actions = btn('К проверкам','audits','','back-action') + btn('Сформировать отчет','report',id,'') + (['admin','validator'].includes(user.role) ? btn('Заключение','conclusion',id) : '');
    const chartPanels = '<div class="chart-grid"><section class="panel"><div id="hist" class="chart"></div></section><section class="panel"><div id="groups-chart" class="chart"></div></section></div>';
    $('content').innerHTML = head(audit.title,`${modelName(audit.model_id)} · ${datasetName(audit.dataset_id)} · ${date(audit.finished_at)}`,actions)
        + overviewSection(audit) + chartPanels + qualitySection(audit) + groupSection(audit.result)
        + stabilitySection(audit) + explanationSection(audit.result.explanation) + findingsSection(audit);
    // запускаем Plotly после добавления контейнеров графиков на страницу
    drawAuditCharts(audit.result);
}
