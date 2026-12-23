# проверяем формулы на малых выборках и сравниваем результаты двух демонстрационных моделей
import pytest
from app.analytics.demo import demo_artifact, demo_frame
from app.analytics.importer import ImportErrorCSV, parse_csv
from app.analytics.metrics import analyze
from app.schemas import AuditCreate


# для небольших тестовых выборок разрешаем сравнение групп уже с двух решений
def config(**kwargs):
    return AuditCreate(title='Тест', dataset_id=1, min_group_size=2, **kwargs)


# на четырёх заявках сверяем ошибки, ROC-AUC и разницу долей одобрений с ручным расчётом
def test_known_confusion_and_group_differences():
    # четыре заявки дают по одному наблюдению в каждой ячейке матрицы ошибок
    data = b'external_key,score,decision,actual_default,group_label\na,0.1,1,0,A\nb,0.2,1,1,A\nc,0.8,0,0,B\nd,0.9,0,1,B\n'
    result = analyze(parse_csv(data), config())
    assert result['quality']['confusion'] == {'tn': 1, 'fp': 1, 'fn': 1, 'tp': 1}
    assert result['quality']['roc_auc'] == .75
    assert result['quality']['false_denial'] == .5
    assert result['fairness']['dp_difference'] == 1
    assert result['fairness']['eo_difference'] == 1


# без исходов можно посчитать одобрения, но нельзя оценить долю ошибок
def test_missing_fields_are_not_zero():
    result = analyze(parse_csv(b'external_key,score\na,0.1\nb,0.8\n'), config())
    assert result['quality']['roc_auc'] is None
    assert result['quality']['confusion'] is None
    assert result['fairness']['dp_difference'] is None
    assert result['risk'] == 'insufficient'
    assert result['approval_rate'] == .5


# намеренно задаём решения вразрез с прогнозом, чтобы проверить режим recorded
def test_recorded_decisions_and_target():
    rows = parse_csv(b'external_key,score,decision,actual_default\na,0.1,0,0\nb,0.9,1,1\nc,0.9,,1\n')
    result = analyze(rows, config(decision_source='recorded', target='default'))
    assert result['coverage']['joint'] == 2
    assert result['quality']['roc_auc'] == 1
    assert result['quality']['confusion'] == {'tn': 0, 'fp': 1, 'fn': 1, 'tp': 0}
    assert result['quality']['false_denial'] == 1


# по очереди передаём файлы с ошибками структуры, формата чисел и состава полей
@pytest.mark.parametrize('content', [b'external_key,score\na,1.1\n', b'external_key,score\na,nan\n', b'external_key,score\na,.1\na,.2\n', b'external_key,score,name\na,.1,Test\n', b'external_key,score,decision\na,.1,maybe\n', b'external_key,score\na,.1,extra\n', b'external_key,score\n'])
def test_invalid_csv(content):
    with pytest.raises(ImportErrorCSV):
        parse_csv(content)


# если в группе отсутствует один из исходов, разрыв EO должен остаться неопределённым
def test_equalized_odds_requires_both_classes():
    rows = parse_csv(b'external_key,score,actual_default,group_label\na,.1,0,A\nb,.2,0,A\nc,.6,1,B\nd,.7,1,B\n')
    result = analyze(rows, config())
    assert result['fairness']['dp_difference'] == 1
    assert result['fairness']['eo_difference'] is None


# на демоданных проверяем объяснение модели и сравнение двух версий
def test_demo_shap_and_stability():
    first = analyze(parse_csv(demo_frame(1).to_csv(index=False).encode()), config(), demo_artifact(1))
    second = analyze(parse_csv(demo_frame(2).to_csv(index=False).encode()), config(), demo_artifact(2), first)
    assert first['explanation']['available']
    assert second['explanation']['available']
    assert second['stability']['approval_rate']['delta'] < -.3
    assert second['quality']['false_denial'] > first['quality']['false_denial']
    assert second['risk'] == 'high'


# не выдаём объяснение, когда переданная модель не воспроизводит прогнозы
def test_explanation_rejects_mismatched_model():
    rows = parse_csv(demo_frame(1, 50).to_csv(index=False).encode())
    result = analyze(rows, config(), demo_artifact(2))
    assert not result['explanation']['available']
    assert 'не совпадают' in result['explanation']['reason']


# проверяем, что уровень риска не подменяет оценку полноты данных
def test_risk_and_completeness_are_independent():
    rows = parse_csv(b'external_key,score,actual_default,group_label\na,.1,0,A\nb,.9,1,A\nc,.1,0,B\nd,.9,1,B\n')
    result = analyze(rows, config())
    assert result['risk'] == 'low'
    # без базовой проверки и данных для SHAP даже при низком риске анализ остаётся частичным
    assert result['completeness'] == 'partial'
    assert result['risk_profile']['errors']['risk'] == 'low'
    assert result['risk_profile']['fairness']['risk'] == 'low'
    assert result['risk_profile']['stability']['risk'] == 'insufficient'
    assert result['risk_profile']['explainability']['risk'] == 'insufficient'


# при смене меток групп сравнение общих показателей и расчёт PSI остаются доступны
def test_comparison_group_mismatch_and_psi():
    raw = b'external_key,score,actual_default,group_label\na,.1,0,A\nb,.9,1,A\nc,.1,0,B\nd,.9,1,B\n'
    old = analyze(parse_csv(raw), config())
    # заменяем только метки групп, чтобы отделить смену состава групп от сдвига прогнозов
    new = analyze(parse_csv(raw.replace(b',A',b',C').replace(b',B',b',D')), config(), baseline=old)
    assert new['comparison_warnings']
    assert new['stability']['dp_difference']['delta'] is None
    assert new['stability']['false_denial']['delta'] == 0
    assert new['stability']['psi']['current'] == 0


# сопоставляем значение PSI при сильном сдвиге с результатом для одинаковых распределений
def test_psi_nonzero_for_distribution_shift():
    from app.analytics.stability import population_stability_index
    assert population_stability_index([100,0],[0,100]) > 1
    assert population_stability_index([10,20],[10,20]) == 0


# восстанавливаем вероятность дефолта по базовому значению и вкладам отдельных признаков
def test_shap_local_reconstructs_prediction():
    from scipy.special import expit
    result = analyze(parse_csv(demo_frame(1, 50).to_csv(index=False).encode()), config(), demo_artifact(1))
    explanation = result['explanation']
    assert explanation['available']
    reconstructed = expit(explanation['base_value'] + sum(x['value'] for x in explanation['local']['contributions']))
    assert reconstructed == pytest.approx(explanation['local']['score'], abs=1e-6)
    assert all(len(x['values']) == 50 for x in explanation['summary'])


# проверяем выбор Fairlearn и значения обеих межгрупповых разностей
def test_fairlearn_integration_if_installed():
    import os
    if os.getenv('TEST_REQUIRE_FAIRLEARN') == '1':
        import fairlearn  # в CI отсутствие Fairlearn должно приводить к ошибке теста
    else:
        pytest.importorskip('fairlearn')
    rows = parse_csv(b'external_key,score,actual_default,group_label\na,.1,0,A\nb,.2,1,A\nc,.8,0,B\nd,.9,1,B\n')
    result = analyze(rows, config())
    assert result['fairness_engine'] == 'Fairlearn'
    assert result['fairness']['dp_difference'] == pytest.approx(1)
    assert result['fairness']['eo_difference'] == pytest.approx(1)
