# браузер выполняет JavaScript страницы, а запросы к API обрабатывает тестовый клиент FastAPI
import base64
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
import pytest
from app.models import Audit
from test_api import client, PASSWORD, HEADERS

ROOT = Path(__file__).resolve().parents[1]


# в браузере проходим путь от входа до отчёта и проверяем интерфейс под разными ролями
def test_browser_workflow(client):
    pw = pytest.importorskip('playwright.sync_api')
    if os.getenv('RUN_BROWSER_TESTS') != '1':
        pytest.skip('RUN_BROWSER_TESTS=1 enables Chromium UI test')
    http, factory = client
    errors = []

    # передаём запросы напрямую, поэтому тест не проверяет сетевое соединение, прокси и cookie браузера
    def bridge(request):
        kwargs = {'headers': HEADERS}
        if request.get('json') is not None:
            kwargs['json'] = request['json']
        # перед отправкой в тестовый клиент восстанавливаем содержимое файла из строки Base64
        if request.get('form') is not None:
            kwargs['data'] = {item['key']:item['value'] for item in request['form'] if 'value' in item}
            kwargs['files'] = {item['key']:(item['filename'],base64.b64decode(item['bytes']),item['type']) for item in request['form'] if 'bytes' in item}
        response = http.request(request['method'],request['path'],**kwargs)
        return {'status':response.status_code,'body':response.text,'type':response.headers.get('content-type','text/plain')}

    with pw.sync_playwright() as playwright:
        chromium = shutil.which('chromium') or os.getenv('CHROMIUM_PATH')
        browser = playwright.chromium.launch(executable_path=chromium, headless=True, args=['--no-sandbox','--disable-dev-shm-usage'])
        page = browser.new_page(viewport={'width':1400,'height':1000}, timezone_id='Europe/Moscow')
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.expose_function('backendRequest',bridge)
        html = re.sub(r'<script\b[^>]*>.*?</script>', '', http.get('/').text, flags=re.S)
        page.set_content(html)
        page.add_style_tag(content=http.get('/static/style.css').text)
        # перенаправляем запросы страницы в тестовый клиент, сохраняя формат ответа браузерного fetch
        page.evaluate('''() => {window.fetch = async (path,options={})=>{
          const request={path,method:options.method || 'GET'};
          if (options.body instanceof FormData) {
            request.form=[];
            for (const [key,value] of options.body.entries()) {
              if (value instanceof File) {
                const bytes=new Uint8Array(await value.arrayBuffer());
                request.form.push({key,filename:value.name,type:value.type,bytes:btoa(Array.from(bytes,x=>String.fromCharCode(x)).join(''))});
              } else request.form.push({key,value});
            }
          } else if (options.body) request.json=JSON.parse(options.body);
          const reply=await backendRequest(request);
          return new Response(reply.body,{status:reply.status,headers:{'Content-Type':reply.type}});
        };}''')
        # подключаем скрипты в порядке из шаблона страницы уже после подмены fetch
        for path in ['/plotly.js','/static/analysis-ui.js','/static/detail-ui.js','/static/app.js']:
            page.add_script_tag(content=http.get(path).text)
        page.locator('#login-form [name=email]').fill('admin@test.local')
        page.locator('#login-form [name=password]').fill(PASSWORD)
        page.locator('#login-form button[type=submit], #login-form button').first.click()
        pw.expect(page.locator('#content h1')).to_have_text('Обзор')
        # сначала задаём порог от имени администратора, затем проверим его в форме запуска
        page.locator('[data-page=settings]').click()
        pw.expect(page.locator('#settings-form')).to_be_visible()
        page.locator('#settings-form [name=threshold]').fill('0.4')
        page.locator('#settings-form button').click()
        pw.expect(page.locator('#notice')).to_have_text('Настройки сохранены')
        page.locator('[data-page=models]').click()
        page.locator('[data-action=add-model]').click()
        page.locator('#modal-form [name=name]').fill('Browser model')
        page.locator('#modal-form [name=version]').fill('v1')
        page.locator('#modal-form button[type=submit]').click()
        pw.expect(page.locator('#content')).to_contain_text('Browser model')
        # через форму загружаем четыре заявки для только что зарегистрированной версии
        page.locator('[data-page=datasets]').click()
        page.locator('[data-action=upload]').click()
        page.locator('#modal-form [name=file]').set_input_files({'name':'test.csv','mimeType':'text/csv','buffer':b'external_key,score,actual_default,group_label\na,.1,0,A\nb,.2,1,A\nc,.8,0,B\nd,.9,1,B\n'})
        page.locator('#modal-form button[type=submit]').click()
        pw.expect(page.locator('#content')).to_contain_text('test.csv')
        # проверяем, что в форму новой проверки подставился порог из настроек администратора
        page.locator('[data-page=new]').click()
        pw.expect(page.locator('#audit-form [name=threshold]')).to_have_value('0.4')
        page.locator('#audit-form [name=min_group_size]').fill('2')
        page.locator('#audit-form button').click()
        pw.expect(page.locator('#content')).to_contain_text('Полнота анализа')
        pw.expect(page.locator('#content')).to_contain_text('Интерпретация')
        pw.expect(page.locator('#hist svg.main-svg').first).to_be_visible()
        # проверяем и появление ссылки, и содержимое скачанного отчёта
        page.locator('[data-action=report]').click()
        page.locator('#modal-form button[type=submit]').click()
        pw.expect(page.locator('#content')).to_contain_text('Скачать HTML')
        href=page.locator('#content a').first.get_attribute('href')
        assert 'Профиль рисков' in http.get(href).text
        page.locator('[data-page=audits]').click()
        page.locator('.filters [name=status]').select_option('failed')
        pw.expect(page.locator('#history')).to_contain_text('Нет записей')
        page.locator('[data-page=users]').click()
        pw.expect(page.locator('#content')).to_contain_text('admin@test.local')
        # для проверки трёх графиков SHAP загружаем модель вместе с соответствующей ей выборкой
        from app.analytics.demo import demo_artifact, demo_frame
        demo = http.post('/api/models',json={'name':'SHAP demo','version':'1','artifact':demo_artifact(1)}).json()
        dataset = http.post('/api/datasets', data={'model_id':demo['id']},files={'file':('demo.csv',demo_frame(1,50).to_csv(index=False).encode(),'text/csv')}).json()
        audited = http.post('/api/audits',json={'title':'SHAP demo audit','dataset_id':dataset['id'],'min_group_size':2}).json()
        assert audited['result']['explanation']['available']
        with factory.begin() as db:
            # в Москве в этот момент уже 12 декабря, поэтому фильтр по дате должен учитывать местное время
            db.get(Audit, audited['id']).finished_at = datetime(2026, 12, 11, 21, 30, tzinfo=timezone.utc)
        page.locator('[data-page=audits]').click()
        details = page.locator(f'[data-action=detail][data-id="{audited["id"]}"]')
        row = page.locator('#history tr').filter(has_text='SHAP demo audit')
        pw.expect(row).to_contain_text('12.12.2026')
        page.locator('.filters [name=from]').fill('2026-12-12')
        page.locator('.filters [name=to]').fill('2026-12-12')
        pw.expect(row).to_be_visible()
        page.locator('.filters [name=from]').fill('2026-12-11')
        page.locator('.filters [name=to]').fill('2026-12-11')
        pw.expect(row).to_have_count(0)
        page.locator('.filters [name=from]').fill('2026-12-12')
        page.locator('.filters [name=to]').fill('2026-12-12')
        details.click()
        for chart in ['shap-chart','shap-summary','shap-local']:
            pw.expect(page.locator(f'#{chart} svg.main-svg').first).to_be_visible()
        # после смены администратора на руководителя проверяем, что недоступные разделы скрыты
        page.locator('#logout').click()
        pw.expect(page.locator('#login-form')).to_be_visible()
        page.locator('#login-form [name=email]').fill('manager@test.local')
        page.locator('#login-form [name=password]').fill(PASSWORD)
        page.locator('#login-form button').first.click()
        pw.expect(page.locator('#content h1')).to_have_text('Обзор')
        pw.expect(page.locator('[data-page=new]')).to_be_hidden()
        pw.expect(page.locator('[data-page=settings]')).to_be_hidden()
        browser.close()
    assert not errors, errors
