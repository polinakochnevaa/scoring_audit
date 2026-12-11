'use strict';

// Presentation of an immutable audit snapshot. No API calculations in the UI.
function overviewSection(audit) {
    const r = audit.result;
    const q = r.quality;
    const target = audit.settings.target === 'repayment' ? 'погашение' : 'дефолт';
    const source = audit.settings.decision_source === 'threshold' ? 'расчет по порогу' : 'решения из CSV';
    return `<section class="panel">
        <h2>Диагностическая оценка ${risk(r.risk)}</h2>
        <p>Полнота анализа: <strong>${esc(completeness[r.completeness] || 'Не определена')}</strong></p>
        ${profileTable(r)}
        ${cards([['Заявки',r.n],['ROC-AUC',fmt(q.roc_auc)],['Одобрения',pct(r.approval_rate)],['Ложные отказы',pct(q.false_denial)]])}
        <p class="form-note">Известные исходы: ${r.coverage.outcomes}/${r.n}; известные решения: ${r.coverage.decisions}/${r.n}; совместное покрытие: ${r.coverage.joint}/${r.n}; групповые метки: ${r.coverage.groups}/${r.n}. Движок: ${esc(r.fairness_engine)}.</p>
        <p>Целевое событие: ${target}; порог: ${audit.threshold}; источник: ${source}.</p>
    </section>`;
}
function qualitySection(audit) {
    const {quality, fairness} = audit.result;
    const {confusion, ...metrics} = {...quality,...fairness};
    return `<section class="panel"><h2>Метрики качества и справедливости</h2>
        ${table(['Показатель','Значение','Контроль','Интерпретация'],Object.entries(metrics).map(([key,value]) => [
            esc(names[key] || key),fmt(value),metricControl(key,audit.settings),esc(metricMeaning[key] || '')]))}
        ${confusion ? `<h3 style="margin-top:20px">Матрица ошибок</h3>${table(['Факт / прогноз','0','1'],[['0',confusion.tn,confusion.fp],['1',confusion.fn,confusion.tp]])}` : ''}
    </section>`;
}
function groupSection(result) {
    const rows = result.groups.map(g => [esc(g.group),g.n,g.decision_n,g.known_n,g.good_n,g.bad_n,pct(g.approval_rate),pct(g.tpr),pct(g.fpr),g.eligible ? 'Да' : 'Нет']);
    return `<section class="panel"><h2>Группы</h2>
        ${table(['Группа','N','Решения','Исходы + решения','Погашение','Дефолт','Одобрения','TPR','FPR','В сравнении'],rows)}
        <p class="form-note">Групповые TPR/FPR всегда относятся к одобрению и погашению, независимо от целевого события метрик качества.</p>
    </section>`;
}
function stabilitySection(audit) {
    const result = audit.result;
    const rows = Object.entries(result.stability).map(([key,value]) => [esc(names[key] || key),fmt(value.previous),fmt(value.current),fmt(value.delta),`≤ ${fmt(key === 'psi' ? audit.settings.max_psi : audit.settings.max_drift)}`]);
    const warnings = (result.comparison_warnings || []).map(w => `<p class="form-note">${esc(w)}</p>`).join('');
    return `<section class="panel"><h2>Устойчивость</h2>
        ${rows.length ? table(['Метрика','База','Текущая','Δ','Контроль'],rows) : 'Базовая проверка не выбрана.'}
        <p class="form-note">PSI показывает изменение распределения вероятности дефолта; 0 означает совпадение. Для PSI используется контрольное значение, а не дельта; для остальных — абсолютная дельта.</p>${warnings}
    </section>`;
}
function explanationSection(explanation) {
    const charts = '<div id="shap-chart" class="chart"></div><div id="shap-summary" class="chart"></div><div id="shap-local" class="chart"></div>';
    return `<section class="panel"><h2>Объяснимость SHAP</h2>
        ${explanation.available ? `${charts}<p class="form-note">Глобальная важность и знаковые вклады в log-odds дефолта; локальное объяснение первой строки выборки. Наличие объяснения не доказывает справедливость или причинность.</p>` : `<p>${esc(explanation.reason)}</p>`}
    </section>`;
}
function findingsSection(audit) {
    const r = audit.result;
    const findings = r.findings.map(f => `<div class="finding ${esc(f.severity)}"><strong>${esc(f.criterion)} · ${esc(risks[f.severity])}</strong><p>${esc(f.description)}</p><p>${esc(f.recommendation)}</p></div>`).join('');
    return `<section class="panel"><h2>Выявленные риски и рекомендации</h2>
        ${findings || 'Превышения рассчитанных порогов не обнаружены.'}
        <h3>Ограничения интерпретации</h3><ul class="limits">${r.limits.map(l => `<li>${esc(l)}</li>`).join('')}</ul>
        <h3>Заключение валидатора</h3><p>${esc(audit.conclusion || 'Не заполнено')}</p>
    </section>`;
}
function drawAuditCharts(result) {
    plot('hist',[{type:'bar',x:result.histogram.labels,y:result.histogram.counts}],'Распределение вероятностей дефолта');
    const traces = ['approval_rate','tpr','fpr'].map(key => ({type:'bar',name:names[key],x:result.groups.map(g=>g.group),y:result.groups.map(g=>g[key])}));
    plot('groups-chart',traces,'Сравнение групп',{barmode:'group',yaxis:{range:[0,1]}});
    if (result.explanation.available) {
        const importance = result.explanation.importance;
        plot('shap-chart',[{type:'bar',orientation:'h',x:importance.map(x=>x.value),y:importance.map(x=>x.feature)}],'Среднее |SHAP|',{margin:{l:165,r:20,t:45,b:50}});
        drawShapDetails(result.explanation);
    }
}
async function detail(id) {
    page = 'audits';
    notice('');
    await loadRegistry();
    const audit = await api('/audits/' + id);
    if (audit.status !== 'completed') {
        $('content').innerHTML = head(audit.title,statuses[audit.status],btn('Назад','audits')+btn('Обновить','detail',id)) + `<section class="panel"><h2>${esc(statuses[audit.status])}</h2><p>${esc(audit.result.error || 'Проверка еще не завершена.')}</p></section>`;
        return;
    }
    const actions = btn('Назад','audits') + btn('Сформировать отчет','report',id,'') + (['admin','validator'].includes(user.role) ? btn('Заключение','conclusion',id) : '');
    const chartPanels = '<div class="chart-grid"><section class="panel"><div id="hist" class="chart"></div></section><section class="panel"><div id="groups-chart" class="chart"></div></section></div>';
    $('content').innerHTML = head(audit.title,`${modelName(audit.model_id)} · ${datasetName(audit.dataset_id)} · ${date(audit.finished_at)}`,actions)
        + overviewSection(audit) + chartPanels + qualitySection(audit) + groupSection(audit.result)
        + stabilitySection(audit) + explanationSection(audit.result.explanation) + findingsSection(audit);
    drawAuditCharts(audit.result);
}
