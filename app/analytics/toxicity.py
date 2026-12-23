# по каждому направлению отдельно определяем уровень риска и число проверенных критериев
from ..schemas import AuditCreate
from .stability import comparable_metrics


# сверяем показатели с порогами, которые действовали в момент запуска проверки
def evaluate(result: dict, config: AuditCreate) -> None:
    findings, limits = result['findings'], result['limits']
    profile = {}

    # для одного направления собираем нарушения и выбираем наибольший выявленный риск
    def dimension(name: str, criteria: list[tuple]) -> None:
        assessed, severities = 0, []
        for criterion, value, limit, lower, recommendation in criteria:
            # пропущенный показатель уменьшает полноту проверки и не считается нарушением
            if value is None:
                limits.append(f'{criterion}: недостаточно данных для расчета.')
                continue
            assessed += 1
            # для ROC-AUC задана нижняя граница, для остальных показателей — верхняя
            if (value < limit if lower else value > limit):
                # отклонение от границы на 0,15 и более даёт высокий риск, меньшее нарушение — средний
                severity = 'high' if abs(value-limit) >= .15 else 'medium'
                severities.append(severity)
                findings.append({'criterion': criterion, 'severity': severity,
                                 'description': f'Значение {value:.3f}; допустимая граница {limit:.3f}.',
                                 'recommendation': recommendation})
        # если ни один критерий не удалось оценить, для этого направления указываем нехватку данных
        level = 'high' if 'high' in severities else 'medium' if severities else 'low' if assessed else 'insufficient'
        profile[name] = {'risk': level, 'assessed': assessed, 'total': len(criteria)}

    q, f = result['quality'], result['fairness']
    dimension('errors', [
        ('ROC-AUC', q['roc_auc'], config.min_auc, True, 'Проверить качество признаков и репрезентативность исходов.'),
        ('Ложные отказы', q['false_denial'], config.max_false_denial, False, 'Исследовать ошибки отказа и процедуру пересмотра.'),
        ('Ошибочные одобрения', q['false_approval'], config.max_false_approval, False, 'Изучить ошибки одобрения и риск чрезмерной долговой нагрузки.')])
    dimension('fairness', [
        ('Demographic parity', f['dp_difference'], config.max_dp, False, 'Исследовать состав групп, условия отбора и причины различий.'),
        ('Equalized odds', f['eo_difference'], config.max_eo, False, 'Проверить ошибки по группам и полноту фактических исходов.')])
    drift = []
    # с границей дрейфа сравниваем модуль изменения, поэтому учитываем и рост, и снижение показателя
    for key in comparable_metrics(result):
        delta = result['stability'].get(key, {}).get('delta')
        drift.append((f'Дрейф {key}', abs(delta) if delta is not None else None, config.max_drift, False,
                      'Проверить сопоставимость выборок и изменение распределений.'))
    psi = result['stability'].get('psi', {}).get('current')
    drift.append(('PSI', psi, config.max_psi, False, 'Проверить причины изменения распределения скоринговых значений.'))
    dimension('stability', drift)
    # без проверяемого объяснения отмечаем нехватку данных для оценки этого направления
    available = result['explanation']['available']
    profile['explainability'] = {'risk': 'low' if available else 'insufficient', 'assessed': int(available), 'total': 1}
    if not available:
        limits.append(result['explanation']['reason'])
    # итоговый риск определяет самое серьёзное из выявленных нарушений
    levels = {p['risk'] for p in profile.values()}
    result['risk'] = 'high' if 'high' in levels else 'medium' if 'medium' in levels else 'low' if 'low' in levels else 'insufficient'
    result['risk_profile'] = profile
    # даже при низком риске проверка может быть неполной из-за пропусков или малых групп
    incomplete_data = any(v != result['n'] for v in result['coverage'].values()) or any(not g['eligible'] for g in result['groups'])
    result['completeness'] = ('complete' if all(p['assessed'] == p['total'] for p in profile.values()) and not incomplete_data and not result['comparison_warnings']
                              else 'partial' if any(p['assessed'] for p in profile.values()) else 'insufficient')
