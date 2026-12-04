#!/usr/bin/env python3
"""퇴근 취소 버튼 + 점심시간대(11:30~13:30) 자동 퇴근 제외 검증 (1.0 빌드 9).

검증 항목
 A. 규칙(순수 계산): 점심시간대 경계(11:30 포함 ~ 13:30 미만), 점심 자동 퇴근 제외가
    켜졌/꺼졌을 때의 판단, 퇴근 취소 후 출근·메모 유지와 초과근무 재계산
 B. 정적 검사: 웹(퇴근 취소 버튼·힌트, 점심 토글 기본 켜짐, 네이티브 동기화 payload),
    네이티브(CommuteLunchWindow·skipLunchExit 저장/디코딩·지오펜스 이탈 분기·독촉/깜빡 미예약),
    codemagic/Xcode 빌드 번호 11
 C. 헤드리스 Chromium + 가짜 네이티브:
    - 퇴근 기록이 있을 때만 [퇴근 취소]가 보이고, 누르면 퇴근만 지우고 출근·메모는 유지
    - 퇴근 취소가 네이티브(clockOut '')·위젯(App Group) 상태까지 갱신
    - 설정 탭 점심 토글 기본 켜짐, 끄고 켜면 즉시 네이티브에 저장
    - 앱이 꺼져 있던 동안의 자동 퇴근 큐: 점심 시각(11:33)은 버리고 저녁(18:10)은 반영
    - 앱이 떠 있을 때의 자동 퇴근 푸시도 점심 시각이면 기록하지 않음

실행:
  PLAYWRIGHT_BROWSERS_PATH=/workspace/work/pw-browsers \\
  LD_LIBRARY_PATH=/workspace/build/pwlibs/usr/lib/x86_64-linux-gnu \\
  python3 tests/verify-cancel-lunch.py
"""
import functools
import http.server
import json
import os
import socketserver
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WWW = os.path.join(ROOT, 'www')
PORT = 8130
URL = f'http://127.0.0.1:{PORT}/index.html'
SHOTS = os.path.join(ROOT, 'tests', 'screens')
SWIFT_DIR = os.path.join(ROOT, 'native', 'geofence-commute', 'ios', 'Sources', 'GeofenceCommutePlugin')

TODAY = datetime.now(ZoneInfo('Asia/Seoul')).strftime('%Y-%m-%d')

results = []


def check(name, ok, detail=''):
    results.append((name, bool(ok), detail))
    print(('PASS  ' if ok else 'FAIL  ') + name + (f'  — {detail}' if detail else ''))


def read(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as f:
        return f.read()


def read_swift(name):
    return read(os.path.join(SWIFT_DIR, name))


# ---------- A. 네이티브/웹과 같은 계산 ----------

def minutes(t):
    h, m = t.split(':')
    return int(h) * 60 + int(m)


def in_lunch(t):
    return 11 * 60 + 30 <= minutes(t) < 13 * 60 + 30


def auto_out_decision(record, time, skip_lunch):
    """CommuteAutoRecordStore.record + GeofenceCommuteManager.handleTransition 과 같은 규칙."""
    r = record or {}
    if skip_lunch and in_lunch(time):
        return 'lunch'
    if not r.get('startTime'):
        return 'prompt'
    if r.get('actualEnd'):
        return 'silent'
    return 'apply'


def cancel_out(record):
    """웹 cancelClockOut 과 같은 규칙: 퇴근만 지우고 출근·메모는 유지."""
    if not record or not record.get('actualEnd'):
        return None
    next_record = dict(record, actualEnd='')
    if not next_record.get('startTime'):
        return None
    return next_record


def overtime(r):
    start, end = minutes(r['startTime']), minutes(r['actualEnd'])
    sched_start, sched_end = minutes(r['regularStart']), minutes(r['regularEnd'])
    early = max(0, min(end, sched_start) - start)
    late = max(0, end - max(start, sched_end))
    return early + late


def rules():
    check('점심시간: 11:29 는 제외 아님', not in_lunch('11:29'))
    check('점심시간: 11:30 부터 제외', in_lunch('11:30'))
    check('점심시간: 11:33(오늘 자동 퇴근 시각) 제외', in_lunch('11:33'))
    check('점심시간: 13:29 까지 제외', in_lunch('13:29'))
    check('점심시간: 13:30 부터는 퇴근으로 봄', not in_lunch('13:30'))
    check('점심시간: 저녁 18:10 은 퇴근', not in_lunch('18:10'))

    lunch_shift = {'startTime': '08:30', 'actualEnd': None}
    check('점심 제외 ON: 11:33 이탈은 자동 퇴근을 만들지 않음',
          auto_out_decision(lunch_shift, '11:33', True) == 'lunch')
    check('점심 제외 OFF: 같은 11:33 이탈도 예전처럼 자동 퇴근',
          auto_out_decision(lunch_shift, '11:33', False) == 'apply')
    check('점심 제외 ON: 저녁 이탈은 자동 퇴근 그대로',
          auto_out_decision(lunch_shift, '18:10', True) == 'apply')
    check('점심 제외 ON: 출근 기록이 없으면 저녁에도 자동 퇴근 안 함',
          auto_out_decision({'startTime': '', 'actualEnd': None}, '18:10', True) == 'prompt')

    before = {'startTime': '08:30', 'actualEnd': '18:10', 'regularStart': '08:30',
              'regularEnd': '17:30', 'memo': '월말 마감'}
    after = cancel_out(before)
    check('퇴근 취소: 퇴근 시간만 지움', after and after['actualEnd'] == '')
    check('퇴근 취소: 출근 시간 유지', after and after['startTime'] == '08:30')
    check('퇴근 취소: 메모·정규 시간 유지',
          after and after['memo'] == '월말 마감' and after['regularEnd'] == '17:30')
    check('퇴근 취소 전 초과근무 40분', overtime(before) == 40)
    check('퇴근 취소: 퇴근 기록이 없으면 아무것도 하지 않음',
          cancel_out({'startTime': '08:30', 'actualEnd': ''}) is None)


def static_checks():
    html = read('www/index.html')
    swift = read_swift('GeofenceCommutePlugin.swift')
    auto = read_swift('CommuteAutoRecord.swift')

    check('웹: [퇴근 취소] 버튼', 'id="cancelOutBtn"' in html and '퇴근 취소</button>' in html)
    check('웹: 퇴근 취소는 전체 삭제와 다른 안내', '퇴근 취소는 <b>퇴근 시간만</b> 지우고' in html
          and 'id="deleteBtn"' in html and 'id="cancelOutHint"' in html)
    check('웹: 퇴근 취소 함수', 'function cancelClockOut()' in html and "$('cancelOutBtn').onclick=cancelClockOut" in html)
    check('웹: 퇴근 취소는 기록에서 actualEnd 만 비움',
          "const next=Object.assign({},saved,{actualEnd:'',updatedAt" in html)
    check('웹: 남은 기록이 없으면 날짜 기록도 비움', 'if(!next.startTime){ delete records[k]; removedRecord=true; }' in html)
    check('웹: 퇴근 취소 뒤 네이티브·위젯 동기화', 'syncNag();\n  syncForget();' in html
          and 'save();\n  }\n  actualEnd.value' in html)
    check('웹: 퇴근 시간이 있을 때만 버튼 표시',
          "const has=!!(saved&&saved.actualEnd)||!!actualEnd.value;" in html)

    check('웹: 점심 제외 토글(기본 체크)', 'id="skipLunchExit" type="checkbox" checked' in html)
    check('웹: 점심 제외 기본값 ON', 'const AUTO_DEFAULTS={clockIn:false,clockOut:false,skipLunch:true' in html)
    check('웹: 점심 제외를 네이티브에 전달', 'skipLunchExit:autoSettings.skipLunch!==false' in html)
    check('웹: 점심 시각 자동 퇴근은 버림(대기 큐도 정리)',
          'function lunchSkipsAutoOut(evt)' in html and 'if(lunchSkipsAutoOut(evt)){ ack.push(evt.id); continue; }' in html)
    check('웹: 점심 푸시도 기록하지 않음', 'if(lunchSkipsAutoOut(data)){' in html
          and "점심시간대라 자동 퇴근은 기록하지 않았어요." in html)
    widget_drain = html[html.index('async function drainWidgetRecords'):html.index('/* ---------- 설정: 퇴근 독촉 알림')]
    check('웹: 위젯 수동 퇴근에는 점심 규칙 미적용', 'lunchSkipsAutoOut' not in widget_drain)

    check('네이티브: 점심시간 기본 경계 11:30~13:30',
          'static let defaultStartMinutes = 11 * 60 + 30' in auto and 'static let defaultEndMinutes = 13 * 60 + 30' in auto)
    check('네이티브: 시각 포함 판정(시작 이상 ~ 종료 미만)',
          'return minutes >= window.startMinutes && minutes < window.endMinutes' in auto)
    check('네이티브: 설정에 skipLunchExit', 'var skipLunchExit: Bool' in auto)
    check('네이티브: 점심 제외 기본 켜짐', 'skipLunchExit: true' in auto)
    check('네이티브: 옛 설정(키 없음)도 안전하게 디코딩',
          'decodeIfPresent(Bool.self, forKey: .skipLunchExit) ?? true' in auto)
    check('네이티브: 설정 payload 에 skipLunchExit', '"skipLunchExit": value.skipLunchExit' in auto)
    check('네이티브: 지오펜스 이탈에 점심 분기',
          'let lunchSkip = settings.skipLunchExit && CommuteLunchWindow.contains(now, settings: settings)' in swift)
    check('네이티브: 점심이면 자동 기록·알림 전에 빠져나감',
          'if lunchSkip {\n            // 점심 먹으러 나갔다 오는 길' in swift)
    check('네이티브: 점심 이탈은 독촉 끄지 않음',
          'updateNagState(inside: inside, witnessedExit: witnessedExit, at: now, lunchSkip: lunchSkip)' in swift
          and 'if lunchSkip { return }' in swift)
    check('네이티브: 토글을 UserDefaults 에 즉시 저장', 'if let value = call.getBool("skipLunchExit") { settings.skipLunchExit = value }' in swift)

    cm = read('codemagic.yaml')
    pbx = read('ios/App/App.xcodeproj/project.pbxproj')
    check('codemagic: 빌드 번호 12 고정', 'APP_BUILD_NUMBER: "12"' in cm and '$BUILD" != "12"' in cm)
    check('Xcode: CURRENT_PROJECT_VERSION = 11 (앱·위젯)',
          pbx.count('CURRENT_PROJECT_VERSION = 12;') == 4 and 'CURRENT_PROJECT_VERSION = 10;' not in pbx)

    readme = read('README.md')
    check('README: 두 기능 문서화', '퇴근 취소' in readme and '11:30~13:30' in readme)


FAKE = r"""
(() => {
  const calls = [];
  window.__calls = calls;
  const listeners = {};
  const seed = window.__autoPendingSeed || [];
  let settings = Object.assign({ autoClockIn: false, autoClockOut: false, skipLunchExit: true },
                               window.__nativeSettingsSeed || {});
  let day = { date: '__TODAY__', clockIn: '', clockOut: '' };
  const queue = seed.map(e => Object.assign({}, e));
  let nagIn = '', nagOut = '';
  const status = () => ({
    settings: Object.assign({}, settings),
    date: day.date, clockIn: day.clockIn, clockOut: day.clockOut,
    pending: queue.map(e => Object.assign({}, e))
  });
  const GeofenceCommute = {
    getStatus: () => Promise.resolve({ location: 'always', notifications: 'granted', monitoring: true,
      backgroundUpdates: false, autoRecord: Object.assign({}, settings) }),
    requestLocationPermission: () => Promise.resolve({ location: 'always', hint: '' }),
    requestNotificationPermission: () => Promise.resolve({ notifications: 'granted', granted: true }),
    getCurrentLocation: () => Promise.resolve({ latitude: 37.24, longitude: 127.14, accuracy: 10 }),
    setGeofence: (a) => Promise.resolve({ location: 'always', notifications: 'granted', monitoring: true, saved: true,
      geofence: { latitude: a.latitude, longitude: a.longitude, radius: a.radius, label: a.label } }),
    clearGeofence: () => Promise.resolve({ location: 'always', notifications: 'granted', monitoring: false }),
    getPendingAction: () => Promise.resolve({}),
    clearDelivered: () => Promise.resolve({}),
    testNotification: () => Promise.resolve({ scheduled: true }),
    testNagNotification: () => Promise.resolve({ scheduled: true }),
    testForgetNotification: () => Promise.resolve({ scheduled: true }),
    syncCommuteNag: (a) => {
      calls.push(['syncCommuteNag', a]);
      nagIn = a.clockIn || ''; nagOut = a.clockOut || '';
      return Promise.resolve({ enabled: a.enabled !== false, date: a.date, regularEnd: a.regularEnd,
        clockIn: nagIn, clockOut: nagOut,
        state: !nagIn ? 'waitingClockIn' : (nagOut ? 'clockedOut' : 'scheduled'),
        rounds: [], scheduled: [], scheduledTimes: [], nextTime: '', totalPhrases: 200,
        forget: { enabled: true, date: a.date, clockIn: nagIn, clockOut: nagOut,
          state: nagOut ? 'clockedOut' : 'waitingExit', exitTime: '', rounds: [], scheduled: [],
          scheduledTimes: [], nextTime: '', totalPhrases: 150 } });
    },
    getNagStatus: () => Promise.resolve({ enabled: true, rounds: [], state: 'waitingClockIn', regularEnd: '17:30' }),
    getForgetStatus: () => Promise.resolve({ enabled: true, date: day.date, clockIn: nagIn, clockOut: nagOut,
      state: nagOut ? 'clockedOut' : 'waitingExit', exitTime: '', rounds: [], scheduled: [], scheduledTimes: [],
      nextTime: '', totalPhrases: 150 }),
    syncAutoRecordSettings: (a) => {
      calls.push(['syncAutoRecordSettings', a]);
      settings = { autoClockIn: !!a.autoClockIn, autoClockOut: !!a.autoClockOut,
                   skipLunchExit: a.skipLunchExit !== false };
      return Promise.resolve(status());
    },
    getAutoRecordStatus: () => { calls.push(['getAutoRecordStatus', {}]); return Promise.resolve(status()); },
    getAutoRecords: () => { calls.push(['getAutoRecords', {}]);
      return Promise.resolve({ records: queue.map(e => Object.assign({}, e)), settings: Object.assign({}, settings) }); },
    ackAutoRecords: (a) => {
      calls.push(['ackAutoRecords', a]);
      const ids = (a && a.ids) || [];
      for (let i = queue.length - 1; i >= 0; i--) if (ids.indexOf(queue[i].id) >= 0) queue.splice(i, 1);
      for (const id of ids) {
        const e = seed.find(x => x.id === id);
        if (e) { if (e.type === 'in') day.clockIn = e.time; else day.clockOut = e.time; }
      }
      return Promise.resolve({ remaining: queue.length });
    },
    syncWidgetState: (a) => { calls.push(['syncWidgetState', a]); return Promise.resolve({ saved: true }); },
    getWidgetRecords: () => { calls.push(['getWidgetRecords', {}]); return Promise.resolve({ records: [], state: {} }); },
    ackWidgetRecords: (a) => { calls.push(['ackWidgetRecords', a]); return Promise.resolve({ remaining: 0 }); },
    reloadWidget: () => Promise.resolve({ reloaded: true }),
    getWidgetStatus: () => Promise.resolve({ available: true }),
    addListener: (event, cb) => { listeners[event] = cb; return Promise.resolve({ remove() {} }); },
    removeAllListeners: () => Promise.resolve()
  };
  window.__listeners = listeners;
  window.Capacitor = {
    isNativePlatform: () => true,
    getPlatform: () => 'ios',
    Plugins: { GeofenceCommute, Filesystem: {}, Share: {}, App: { getInfo: () => Promise.resolve({ version: '1.0', build: '12' }) } },
    registerPlugin: () => GeofenceCommute,
    isPluginAvailable: () => true,
    convertFileSrc: (u) => u,
    PluginHeaders: []
  };
})();
"""


def headless():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=WWW)
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(('127.0.0.1', PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    errors = []
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 393, "height": 852}, device_scale_factor=2,
                                      is_mobile=True, has_touch=True, locale="ko-KR",
                                      timezone_id="Asia/Seoul")
            seeded = {TODAY: {'startTime': '08:30', 'actualEnd': '11:33', 'regularStart': '08:30',
                              'regularEnd': '17:30', 'memo': '점심 전 기록', 'overtime': 0}}
            ctx.add_init_script(f"localStorage.setItem('ot.local.records', {json.dumps(json.dumps(seeded))});")
            ctx.add_init_script(FAKE.replace('__TODAY__', TODAY))
            page = ctx.new_page()
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('dialog', lambda d: d.accept())
            page.goto(URL, wait_until='load')
            page.wait_for_timeout(900)

            check('퇴근 기록이 있으면 [퇴근 취소] 표시', page.is_visible('#cancelOutBtn'))
            check('퇴근 취소 안내도 함께 표시', page.is_visible('#cancelOutHint'))
            check('전체 삭제 버튼은 그대로', page.is_visible('#deleteBtn'))
            page.screenshot(path=os.path.join(SHOTS, '30-cancel-out.png'), full_page=True)

            page.click('#cancelOutBtn')
            page.wait_for_timeout(700)
            saved = page.evaluate(f'window.__ot.records["{TODAY}"]')
            check('퇴근 취소: 퇴근 시간이 비워짐', bool(saved) and saved['actualEnd'] == '',
                  json.dumps(saved, ensure_ascii=False))
            check('퇴근 취소: 출근 08:30 유지', bool(saved) and saved['startTime'] == '08:30')
            check('퇴근 취소: 메모 유지', bool(saved) and saved['memo'] == '점심 전 기록')
            check('퇴근 취소: 초과근무 0분', bool(saved) and saved['overtime'] == 0)
            check('퇴근 취소: 입력칸도 비움', page.input_value('#actualEnd') == '')
            check('퇴근 취소: 버튼이 사라짐', not page.is_visible('#cancelOutBtn'))
            check('퇴근 취소: 안내 문구', '퇴근 기록을 취소했어요' in page.inner_text('#feedback'),
                  page.inner_text('#feedback'))
            # 1.0 (12): 퇴근을 취소하면 다시 '근무 중'이므로 카드에는 '진행 중'으로 보인다.
            check('퇴근 취소: 일별 카드 퇴근 진행 중', page.inner_text('#dailyOut') == '진행 중',
                  page.inner_text('#dailyOut'))
            nag = page.evaluate("window.__calls.filter(c=>c[0]==='syncCommuteNag').pop()")
            check('퇴근 취소: 네이티브에 clockOut 빈 값 전달', bool(nag and nag[1]['clockOut'] == ''),
                  json.dumps(nag[1], ensure_ascii=False) if nag else 'none')
            check('퇴근 취소: 출근 시각은 그대로 전달', bool(nag and nag[1]['clockIn'] == '08:30'),
                  json.dumps(nag[1], ensure_ascii=False) if nag else 'none')
            widget = page.evaluate("window.__calls.filter(c=>c[0]==='syncWidgetState').pop()")
            widget_payload = json.loads(widget[1]['payload']) if widget else {}
            check('퇴근 취소: 위젯 상태도 근무 중(퇴근 비움)',
                  widget_payload.get('clockIn') == '08:30' and widget_payload.get('clockOut') == '',
                  json.dumps(widget_payload, ensure_ascii=False))
            page.screenshot(path=os.path.join(SHOTS, '31-cancel-out-done.png'), full_page=True)

            # 입력칸에만 있는 (아직 저장 안 한) 퇴근 시간도 취소할 수 있다.
            page.fill('#actualEnd', '18:00')
            page.wait_for_timeout(300)
            check('저장 전 퇴근 시간을 넣어도 [퇴근 취소] 표시', page.is_visible('#cancelOutBtn'))
            page.click('#cancelOutBtn')
            page.wait_for_timeout(400)
            check('저장 전 시간은 입력칸만 비움', page.input_value('#actualEnd') == '')
            check('저장 전 시간 취소는 기록을 만들지 않음',
                  page.evaluate(f'window.__ot.records["{TODAY}"].actualEnd') == '')

            # 설정 탭: 점심 제외 토글
            page.click('#settingsTab')
            page.wait_for_timeout(500)
            check('설정: 점심 제외 토글 기본 켜짐', page.is_checked('#skipLunchExit'))
            plan = page.inner_text('#autoPlan')
            check('설정 카드: 점심 제외 상태 표시', '점심 제외 시간대' in plan and '11:30~13:30' in plan
                  and '켜짐' in plan, plan.replace('\n', ' | ')[:200])
            page.screenshot(path=os.path.join(SHOTS, '32-lunch-setting.png'), full_page=True)
            page.uncheck('#skipLunchExit')
            page.wait_for_timeout(400)
            call = page.evaluate("window.__calls.filter(c=>c[0]==='syncAutoRecordSettings').pop()")
            check('점심 제외 OFF → 즉시 네이티브 동기화', bool(call and call[1]['skipLunchExit'] is False),
                  json.dumps(call[1], ensure_ascii=False) if call else 'none')
            check('점심 제외 OFF → localStorage 저장',
                  page.evaluate("JSON.parse(localStorage.getItem('ot.autoRecord.v1')).skipLunch") is False)
            page.check('#skipLunchExit')
            page.wait_for_timeout(400)
            call = page.evaluate("window.__calls.filter(c=>c[0]==='syncAutoRecordSettings').pop()")
            check('점심 제외 다시 ON → 네이티브 true', bool(call and call[1]['skipLunchExit'] is True),
                  json.dumps(call[1], ensure_ascii=False) if call else 'none')

            # 앱이 떠 있을 때 점심 시각 자동 퇴근 푸시
            page.click('#recordTab')
            page.wait_for_timeout(200)
            page.fill('#actualEnd', '')
            page.evaluate(f"""() => window.__ot.handleAutoRecordPush({{
                id:'{TODAY}-out-1133', date:'{TODAY}', type:'out', time:'11:33', epoch:1795906380000 }})""")
            page.wait_for_timeout(500)
            check('점심 푸시: 기록에 퇴근이 생기지 않음',
                  page.evaluate(f'window.__ot.records["{TODAY}"].actualEnd') == '')
            check('점심 푸시: 안내 문구', '점심시간대' in page.inner_text('#feedback'), page.inner_text('#feedback'))
            ack = page.evaluate("window.__calls.filter(c=>c[0]==='ackAutoRecords').pop()")
            check('점심 푸시: 큐에서는 정리', bool(ack and f'{TODAY}-out-1133' in ack[1]['ids']),
                  json.dumps(ack, ensure_ascii=False) if ack else 'none')

            page.evaluate(f"""() => window.__ot.handleAutoRecordPush({{
                id:'{TODAY}-out-1810', date:'{TODAY}', type:'out', time:'18:10', epoch:1795929600000 }})""")
            page.wait_for_timeout(500)
            check('저녁 푸시: 퇴근 18:10 은 기록', page.evaluate(f'window.__ot.records["{TODAY}"].actualEnd') == '18:10')

            # 앱이 꺼져 있던 동안 쌓인 큐: 점심은 버리고 저녁은 반영
            ctx2 = browser.new_context(viewport={"width": 393, "height": 852}, device_scale_factor=2,
                                       is_mobile=True, has_touch=True, locale="ko-KR",
                                       timezone_id="Asia/Seoul")
            ctx2.add_init_script(f"localStorage.setItem('ot.local.records', {json.dumps(json.dumps({TODAY: {'startTime': '08:30', 'actualEnd': '', 'regularStart': '08:30', 'regularEnd': '17:30', 'memo': '', 'overtime': 0}}))});")
            ctx2.add_init_script(f'window.__autoPendingSeed = {json.dumps([{"id": "lunch-out", "date": TODAY, "type": "out", "time": "11:33", "epoch": 1795906380000.0}, {"id": "evening-out", "date": TODAY, "type": "out", "time": "18:10", "epoch": 1795929600000.0}])};')
            ctx2.add_init_script(FAKE.replace('__TODAY__', TODAY))
            page2 = ctx2.new_page()
            page2.on('pageerror', lambda e: errors.append('p2:' + str(e)))
            page2.on('dialog', lambda d: d.accept())
            page2.goto(URL, wait_until='load')
            page2.wait_for_timeout(1000)
            saved2 = page2.evaluate(f'window.__ot.records["{TODAY}"]')
            check('종료 상태 큐: 점심 11:33 은 건너뛰고 저녁 18:10 만 반영',
                  bool(saved2) and saved2['actualEnd'] == '18:10', json.dumps(saved2, ensure_ascii=False))
            ack2 = page2.evaluate("window.__calls.filter(c=>c[0]==='ackAutoRecords').map(c=>c[1].ids)")
            flat = [i for ids in ack2 for i in ids]
            check('종료 상태 큐: 점심 기록도 큐에서 정리',
                  'lunch-out' in flat and 'evening-out' in flat, json.dumps(ack2, ensure_ascii=False))

            # 점심 제외를 끄면 예전처럼 11:33 도 자동 퇴근으로 기록된다
            ctx3 = browser.new_context(viewport={"width": 393, "height": 852}, device_scale_factor=2,
                                       is_mobile=True, has_touch=True, locale="ko-KR",
                                       timezone_id="Asia/Seoul")
            ctx3.add_init_script(f"localStorage.setItem('ot.local.records', {json.dumps(json.dumps({TODAY: {'startTime': '08:30', 'actualEnd': '', 'regularStart': '08:30', 'regularEnd': '17:30', 'memo': '', 'overtime': 0}}))});")
            ctx3.add_init_script("localStorage.setItem('ot.autoRecord.v1', JSON.stringify({clockIn:false,clockOut:false,skipLunch:false}));")
            ctx3.add_init_script('window.__nativeSettingsSeed = { autoClockIn: false, autoClockOut: false, skipLunchExit: false };')
            ctx3.add_init_script(f'window.__autoPendingSeed = {json.dumps([{"id": "lunch-out", "date": TODAY, "type": "out", "time": "11:33", "epoch": 1795906380000.0}])};')
            ctx3.add_init_script(FAKE.replace('__TODAY__', TODAY))
            page3 = ctx3.new_page()
            page3.on('pageerror', lambda e: errors.append('p3:' + str(e)))
            page3.goto(URL, wait_until='load')
            page3.wait_for_timeout(900)
            check('점심 제외 OFF: 11:33 자동 퇴근 그대로 기록',
                  page3.evaluate(f'window.__ot.records["{TODAY}"].actualEnd') == '11:33')
            check('점심 제외 OFF: 설정 카드도 꺼짐',
                  '자동 퇴근 제외 꺼짐' in page3.evaluate("document.getElementById('autoPlan').innerText"))

            check('자바스크립트 오류 없음', not errors, '; '.join(errors[:3]))
            browser.close()
    finally:
        httpd.shutdown()

    failed = [r for r in results if not r[1]]
    print('\n' + '=' * 60)
    print(f'{len(results) - len(failed)}/{len(results)} 통과')
    for name, _, detail in failed:
        print(f'  실패: {name} — {detail}')
    print('=' * 60)
    return 0 if not failed else 1


def main():
    os.makedirs(SHOTS, exist_ok=True)
    rules()
    static_checks()
    return headless()


if __name__ == '__main__':
    raise SystemExit(main())
