'use strict';
// пояснения к показателям выводим рядом с их значениями в карточке проверки
const metricMeaning = {
    roc_auc: 'Способность ранжировать два класса; 0,5 — случайное ранжирование, 1 — идеальное.',
    precision: 'Доля верных положительных прогнозов среди положительных прогнозов.',
    recall: 'Доля выявленных положительных исходов среди фактических положительных исходов.',
    f1: 'Гармоническое среднее precision и recall.',
    tpr: 'Доля верных положительных прогнозов среди положительных исходов выбранной цели.',
    fpr: 'Доля ложных положительных прогнозов среди отрицательных исходов выбранной цели.',
    false_denial: 'Доля отказов среди заявок с известным погашением.',
    false_approval: 'Доля одобрений среди заявок с известным дефолтом.',
    dp_difference: 'Максимальная разница долей одобрения между допустимыми группами; 0 — равные доли.',
    eo_difference: 'Максимум различий TPR и FPR групп; 0 — равные частоты ошибок.',
    tpr_gap: 'Максимальная разница долей одобрения среди погасивших займ.',
    fpr_gap: 'Максимальная разница долей одобрения среди допустивших дефолт.'
};
// для каждого показателя выводим допустимую границу и направление сравнения
function metricControl(key, settings) {
    const rules = {roc_auc:['min_auc','≥'],false_denial:['max_false_denial','≤'],false_approval:['max_false_approval','≤'],dp_difference:['max_dp','≤'],eo_difference:['max_eo','≤']};
    const rule = rules[key];
    return rule && settings[rule[0]] != null ? `${rule[1]} ${fmt(settings[rule[0]])}` : '—';
}
// рядом с риском показываем, сколько критериев удалось рассчитать по каждому направлению
function profileTable(result) {
    return table(['Направление','Риск по доступным данным','Критерии рассчитаны'], Object.entries(result.risk_profile || {}).map(([key, item]) => [esc(dimensions[key] || key), risk(item.risk), `${item.assessed}/${item.total}`]));
}
// задаём диапазон и шаг числового поля до отправки формы на сервер
function numberField(name,label,value,min=0,max=1,step=.01) {
    return field(name,label,value,'number',`required min="${min}" max="${max}" step="${step}"`);
}
// одинаковые ограничения используются и в общих настройках, и при отдельном запуске
const settingFields = [
    ['threshold','Порог вероятности дефолта'],['max_dp','Максимум разницы одобрений (DP)'],['max_eo','Максимум разницы ошибок (EO)'],
    ['min_auc','Минимум ROC-AUC'],['max_false_denial','Максимум ложных отказов'],['max_false_approval','Максимум ошибочных одобрений'],
    ['max_drift','Максимум абсолютного дрейфа'],['max_psi','Максимум PSI',0,10],['min_group_size','Минимум решений в группе',2,10000,1]
];
// администратор меняет значения по умолчанию для будущих проверок
async function settingsPage() {
    if (!isAdmin()) return;
    const defaults = await api('/settings');
    $('content').innerHTML = head('Настройки проверок','Контрольные значения по умолчанию для новых аудитов') + `<form id="settings-form" class="panel"><div class="grid">${settingFields.map(([key,label,min,max,step])=>numberField(key,label,defaults[key],min,max,step)).join('')}${selectField('target','Целевое событие','<option value="repayment">Погашение</option><option value="default">Дефолт</option>')}${selectField('decision_source','Источник решений','<option value="threshold">По порогу</option><option value="recorded">Решения CSV</option>')}</div><p class="form-note">Изменения применяются к новым проверкам. Исторические результаты сохраняют исходные настройки.</p><button>Сохранить настройки</button></form>`;
    const form = $('settings-form');
    form.elements.namedItem('target').value = defaults.target;
    form.elements.namedItem('decision_source').value = defaults.decision_source;
    // перед сохранением переводим текстовые значения числовых полей в числа
    form.onsubmit = async event => {
        event.preventDefault();
        const data = Object.fromEntries(new FormData(form));
        settingFields.forEach(([key]) => data[key] = Number(data[key]));
        try { await api('/settings','PUT',data); notice('Настройки сохранены',true); }
        catch (error) { notice(error.message); }
    };
}
// выводим русское название известного признака или его исходное имя из CSV
function featureLabel(key) {
    return {feature_debt_ratio:'Долговая нагрузка',feature_income_index:'Индекс дохода',feature_history_index:'Индекс кредитной истории'}[key] || key;
}
// показываем распределение вкладов по заявкам и отдельно разбираем один прогноз
function drawShapDetails(explanation) {
    if (!explanation.summary || !explanation.local) return;
    plot('shap-summary', explanation.summary.map(item => ({type:'box', orientation:'h', x:item.values, name:featureLabel(item.feature), boxpoints:'all', jitter:.4, pointpos:0, marker:{size:3}})), 'Распределение вкладов SHAP', {margin:{l:20,r:20,t:50,b:50},showlegend:false,xaxis:{title:'log-odds дефолта'},yaxis:{automargin:true,autorange:'reversed'}});
    // на каскадной диаграмме прибавляем вклады со знаком к базовому логарифму шансов
    const local = explanation.local;
    plot('shap-local',[{type:'waterfall', x:['База',...local.contributions.map(x=>featureLabel(x.feature)),'Прогноз'], y:[explanation.base_value,...local.contributions.map(x=>x.value),0], measure:['absolute',...local.contributions.map(()=> 'relative'),'total'],increasing:{marker:{color:'#a54e5d'}},decreasing:{marker:{color:'#447a67'}},totals:{marker:{color:'#80506c'}}}], `Заявка ${local.external_key} · риск ${pct(local.score)}`, {margin:{l:65,r:20,t:50,b:65},xaxis:{automargin:true},yaxis:{title:'log-odds дефолта'}});
}
