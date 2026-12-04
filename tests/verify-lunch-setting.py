#!/usr/bin/env python3
"""점심 제외 시간대 직접 설정(시작·종료) 검증 (1.0 빌드 11).

검증 항목
 A. 규칙(순수 계산): 시작 < 종료 검증, 설정한 시간대 경계(시작 이상 ~ 종료 미만),
    잘못된 값일 때 기본 11:30~13:30 으로 되돌아가는지
 B. 정적 검사: 웹(시작·종료 입력칸·기본값·체크 해제 시 비활성·요약 문구·검증 함수),
    네이티브(Settings.lunchStart/lunchEnd 저장·옛 설정 디코딩·payload·syncAutoRecordSettings 검증·
    CommuteLunchWindow 가 설정값을 씀), 빌드 11, 기존 UIScene 구조·최소 iOS 15.0 유지
 C. 헤드리스 Chromium + 가짜 네이티브:
    - 기본 11:30·13:30, 체크 켜짐이면 입력 가능·요약에 표시
    - 12:00~13:00 으로 바꾸면 즉시 저장·네이티브 동기화·경계 판정이 바뀜
    - 시작이 종료보다 늦으면 안내 문구를 띄우고 저장하지 않음(이전 시간대 유지)
    - 다시 고치면 안내가 사라지고 저장
    - 체크를 끄면 입력칸이 잠기고, 켜면 다시 열림
    - 앱을 꺼 둔 동안의 자동 퇴근 큐도 설정한 시간대 기준으로 거른다
    - 새로 고침해도 저장한 시간대가 유지됨

실행:
  PLAYWRIGHT_BROWSERS_PATH=/workspace/work/pw-browsers \\
  LD_LIBRARY_PATH=/workspace/build/pwlibs/usr/lib/x86_64-linux-gnu \\
  python3 tests/verify-lunch-setting.py
"""
import functools
import http.server
import json
import os
import plistlib
import socketserver
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WWW = os.path.join(ROOT, 'www')
PORT = 8131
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


def minutes(t):
    h, m = t.split(':')
    return int(h) * 60 + int(m)


# ---------- A. 웹/네이티브와 같은 계산 ----------

DEFAULT_START, DEFAULT_END = '11:30', '13:30'


def range_error(start, end):
    if not start or not end:
        return 'empty'
    if minutes(start) == minutes(end):
        return 'same'
    if minutes(start) > minutes(end):
        return 'reversed'
    return ''


def bounds(start, end):
    if range_error(start, end):
        return minutes(DEFAULT_START), minutes(DEFAULT_END)
    return minutes(start), minutes(end)


def in_window(t, start, end):
    a, b = bounds(start, end)
    return a <= minutes(t) < b


def pure_checks():
    check('검증: 11:30~13:30 유효', range_error('11:30', '13:30') == '')
    check('검증: 빈 값은 안내', range_error('', '13:30') == 'empty' and range_error('11:30', '') == 'empty')
    check('검증: 시작=종료는 안내', range_error('12:00', '12:00') == 'same')
    check('검증: 시작이 종료보다 늦으면 안내', range_error('14:00', '13:00') == 'reversed')
    check('검증: 00:00~23:59 유효', range_error('00:00', '23:59') == '')

    check('경계: 기본 11:30 부터 제외', in_window('11:30', DEFAULT_START, DEFAULT_END))
    check('경계: 기본 13:29 까지 제외', in_window('13:29', DEFAULT_START, DEFAULT_END))
    check('경계: 기본 13:30 은 제외 아님', not in_window('13:30', DEFAULT_START, DEFAULT_END))
    check('경계: 기본 11:29 는 제외 아님', not in_window('11:29', DEFAULT_START, DEFAULT_END))

    check('설정 12:00~13:00: 12:00 제외', in_window('12:00', '12:00', '13:00'))
    check('설정 12:00~13:00: 12:30 제외', in_window('12:30', '12:00', '13:00'))
    check('설정 12:00~13:00: 11:45 는 퇴근', not in_window('11:45', '12:00', '13:00'))
    check('설정 12:00~13:00: 13:00 은 퇴근', not in_window('13:00', '12:00', '13:00'))

    check('잘못된 14:00~13:00 은 기본 11:30~13:30 으로',
          bounds('14:00', '13:00') == (minutes('11:30'), minutes('13:30')))
    check('잘못된 빈 값은 기본 시간대로', bounds('', '') == (minutes('11:30'), minutes('13:30')))


# ---------- B. 정적 검사 ----------

def static_checks():
    html = read('www/index.html')
    auto = read(os.path.join(SWIFT_DIR, 'CommuteAutoRecord.swift'))
    swift = read(os.path.join(SWIFT_DIR, 'GeofenceCommutePlugin.swift'))
    cm = read('codemagic.yaml')
    pbx = read('ios/App/App.xcodeproj/project.pbxproj')
    readme = read('README.md')

    check('웹: 점심 제외 시작 입력칸(type=time, 기본 11:30)',
          'id="lunchStart" type="time" value="11:30"' in html)
    check('웹: 점심 제외 종료 입력칸(type=time, 기본 13:30)',
          'id="lunchEnd" type="time" value="13:30"' in html)
    check('웹: 두 입력칸이 한 줄(row)에 나란히', '<div class="lunch-row" style="margin-top:8px">' in html
          and '.lunch-row{display:grid;grid-template-columns:1fr 1fr;gap:10px}' in html
          and '점심 제외 시작' in html and '점심 제외 종료' in html)
    check('웹: 체크박스 문구의 시간이 설정값으로 바뀜', 'id="lunchLabelTimes"' in html)
    check('웹: 기본값 상수 11:30·13:30',
          "const LUNCH_DEFAULT_START='11:30', LUNCH_DEFAULT_END='13:30';" in html)
    check('웹: 체크 해제 시 입력칸 비활성',
          'start.disabled=!autoSettings.skipLunch;' in html and 'end.disabled=!autoSettings.skipLunch;' in html)
    check('웹: 시작 < 종료 검증 함수', 'function lunchRangeError(start,end){' in html
          and 'if(a===b) return' in html and 'if(a>b) return' in html)
    check('웹: 잘못된 입력 안내 문구 자리', 'id="lunchError"' in html and 'function setLunchError(msg){' in html)
    check('웹: 요약에 설정한 시간대 표시',
          "lines.push('점심 제외 시간대 <b>'+lunchWindowText()+'</b> 자동 퇴근 제외 <b>'" in html)
    check('웹: 저장값에 lunchStart·lunchEnd', 'lunchStart:LUNCH_DEFAULT_START,lunchEnd:LUNCH_DEFAULT_END' in html
          and 'lunchStart:(skip&&!err)?startVal:autoSettings.lunchStart' in html)
    check('웹: 이전 저장값(시간 없음)·잘못된 값은 기본 시간대로',
          'function autoSettingsFrom(raw){' in html
          and 'if(lunchRangeError(s.lunchStart,s.lunchEnd)){ s.lunchStart=LUNCH_DEFAULT_START; s.lunchEnd=LUNCH_DEFAULT_END; }' in html)
    check('웹: 시간대 판정이 설정값을 씀', 'function lunchBounds(s){' in html
          and 'let a=min(s.lunchStart||LUNCH_DEFAULT_START), b=min(s.lunchEnd||LUNCH_DEFAULT_END);' in html)

    check('네이티브: Settings 에 lunchStart·lunchEnd', 'var lunchStart: String' in auto and 'var lunchEnd: String' in auto)
    check('네이티브: 기본 11:30·13:30',
          'static let defaultStartText = "11:30"' in auto and 'static let defaultEndText = "13:30"' in auto)
    check('네이티브: 옛 설정(키 없음)도 안전하게 디코딩',
          'decodeIfPresent(String.self, forKey: .lunchStart) ?? CommuteLunchWindow.defaultStartText' in auto
          and 'decodeIfPresent(String.self, forKey: .lunchEnd) ?? CommuteLunchWindow.defaultEndText' in auto)
    check('네이티브: HH:MM 파싱·정규화', 'static func minutes(from text: String) -> Int?' in auto
          and 'static func normalized(start: String, end: String)' in auto and 'startMinutes < endMinutes' in auto)
    check('네이티브: 설정값으로 시간대 판정',
          'static func contains(_ date: Date,' in auto
          and 'settings: CommuteAutoRecordStore.Settings = CommuteAutoRecordStore.settings' in auto
          and 'let window = normalized(start: settings.lunchStart, end: settings.lunchEnd)' in auto)
    check('네이티브: payload 에 lunchStart·lunchEnd',
          '"lunchStart": value.lunchStart' in auto and '"lunchEnd": value.lunchEnd' in auto)
    check('네이티브: 점심 분기가 저장된 설정을 씀',
          'let lunchSkip = settings.skipLunchExit && CommuteLunchWindow.contains(now, settings: settings)' in swift)
    check('네이티브: syncAutoRecordSettings 가 두 시각을 검증 후 저장',
          'if let start = call.getString("lunchStart"),' in swift
          and 'startMinutes < endMinutes {' in swift
          and 'settings.lunchStart = CommuteLunchWindow.text(startMinutes)' in swift)

    check('codemagic: 빌드 번호 11 고정', 'APP_BUILD_NUMBER: "11"' in cm and '$BUILD" != "11"' in cm)
    check('Xcode: CURRENT_PROJECT_VERSION = 11 (앱·위젯)', pbx.count('CURRENT_PROJECT_VERSION = 11;') == 4
          and 'CURRENT_PROJECT_VERSION = 10;' not in pbx)

    # 기존(빌드 10) 구조 유지
    info = plistlib.load(open(os.path.join(ROOT, 'ios/App/App/Info.plist'), 'rb'))
    delegate = read('ios/App/App/AppDelegate.swift')
    manifest = info.get('UIApplicationSceneManifest') or {}
    check('유지: Info.plist UIApplicationSceneManifest', bool(manifest))
    check('유지: SceneDelegate', 'class SceneDelegate: UIResponder, UIWindowSceneDelegate' in delegate)
    check('유지: CommuteBootstrap.start()', 'CommuteBootstrap.start()' in delegate
          and 'public enum CommuteBootstrap' in swift)
    check('유지: 최소 iOS 15.0', pbx.count('IPHONEOS_DEPLOYMENT_TARGET = 15.0;') == 4
          and "platform :ios, '15.0'" in read('ios/App/Podfile'))
    check('README: 점심 시작·종료 설정 문서화',
          '점심 제외 시작·종료' in readme and 'lunchStart' in readme and '시작 < 종료' in readme)


# ---------- C. 헤드리스 ----------

FAKE = r"""
(() => {
  const calls = [];
  window.__calls = calls;
  const listeners = {};
  const seed = window.__autoPendingSeed || [];
  // 실제 네이티브(UserDefaults)처럼 새로 고침해도 설정이 남도록 localStorage 에도 둔다.
  const savedNative = (() => { try { return JSON.parse(localStorage.getItem('fake.native.settings') || 'null'); } catch (e) { return null; } })();
  let settings = Object.assign({ autoClockIn: false, autoClockOut: false, skipLunchExit: true,
                                 lunchStart: '11:30', lunchEnd: '13:30' },
                               window.__nativeSettingsSeed || {}, savedNative || {});
  let day = { date: '__TODAY__', clockIn: '', clockOut: '' };
  const queue = seed.map(e => Object.assign({}, e));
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
    setGeofence: (a) => Promise.resolve({ location: 'always', notifications: 'granted', monitoring: true, saved: true }),
    clearGeofence: () => Promise.resolve({ location: 'always', notifications: 'granted', monitoring: false }),
    getPendingAction: () => Promise.resolve({}),
    clearDelivered: () => Promise.resolve({}),
    testNotification: () => Promise.resolve({ scheduled: true }),
    testNagNotification: () => Promise.resolve({ scheduled: true }),
    testForgetNotification: () => Promise.resolve({ scheduled: true }),
    syncCommuteNag: (a) => {
      calls.push(['syncCommuteNag', a]);
      return Promise.resolve({ enabled: true, date: a.date, regularEnd: a.regularEnd,
        clockIn: a.clockIn || '', clockOut: a.clockOut || '', state: 'waitingClockIn',
        rounds: [], scheduled: [], scheduledTimes: [], nextTime: '', totalPhrases: 200,
        forget: { enabled: true, date: a.date, clockIn: '', clockOut: '', state: 'waitingExit',
          exitTime: '', rounds: [], scheduled: [], scheduledTimes: [], nextTime: '', totalPhrases: 150 } });
    },
    getNagStatus: () => Promise.resolve({ enabled: true, rounds: [], state: 'waitingClockIn', regularEnd: '17:30' }),
    getForgetStatus: () => Promise.resolve({ enabled: true, date: day.date, clockIn: '', clockOut: '',
      state: 'waitingExit', exitTime: '', rounds: [], scheduled: [], scheduledTimes: [], nextTime: '', totalPhrases: 150 }),
    syncAutoRecordSettings: (a) => {
      calls.push(['syncAutoRecordSettings', a]);
      // 실제 네이티브처럼 두 시각이 유효할 때만 바꾼다.
      const valid = (t) => /^\d{2}:\d{2}$/.test(t || '');
      const mins = (t) => { const [h, m] = t.split(':').map(Number); return h * 60 + m; };
      settings = { autoClockIn: !!a.autoClockIn, autoClockOut: !!a.autoClockOut,
                   skipLunchExit: a.skipLunchExit !== false,
                   lunchStart: settings.lunchStart, lunchEnd: settings.lunchEnd };
      if (valid(a.lunchStart) && valid(a.lunchEnd) && mins(a.lunchStart) < mins(a.lunchEnd)) {
        settings.lunchStart = a.lunchStart; settings.lunchEnd = a.lunchEnd;
      }
      localStorage.setItem('fake.native.settings', JSON.stringify(settings));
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
  window.__fakeSettings = () => Object.assign({}, settings);
  window.Capacitor = {
    isNativePlatform: () => true,
    getPlatform: () => 'ios',
    Plugins: { GeofenceCommute, Filesystem: {}, Share: {}, App: { getInfo: () => Promise.resolve({ version: '1.0', build: '11' }) } },
    registerPlugin: () => GeofenceCommute,
    isPluginAvailable: () => true,
    convertFileSrc: (u) => u,
    PluginHeaders: []
  };
})();
"""


def new_context(browser, errors, auto_settings=None, seed=None, records=None):
    ctx = browser.new_context(viewport={"width": 401, "height": 900}, device_scale_factor=2,
                              is_mobile=True, has_touch=True, locale="ko-KR",
                              timezone_id="Asia/Seoul")
    if auto_settings is not None:
        ctx.add_init_script(
            f"localStorage.setItem('ot.autoRecord.v1', {json.dumps(json.dumps(auto_settings))});")
    if records is not None:
        ctx.add_init_script(
            f"localStorage.setItem('ot.local.records', {json.dumps(json.dumps(records))});")
    if seed is not None:
        ctx.add_init_script(f'window.__autoPendingSeed = {json.dumps(seed)};')
    ctx.add_init_script(FAKE.replace('__TODAY__', TODAY))
    page = ctx.new_page()
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('dialog', lambda d: d.accept())
    return ctx, page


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

            # --- 1) 기본값 · 저장 · 경계 판정 ---
            ctx, page = new_context(browser, errors)
            page.goto(URL, wait_until='load')
            page.wait_for_timeout(900)
            page.click('#settingsTab')
            page.wait_for_timeout(400)

            check('입력칸 기본 시작 11:30', page.input_value('#lunchStart') == '11:30',
                  page.input_value('#lunchStart'))
            check('입력칸 기본 종료 13:30', page.input_value('#lunchEnd') == '13:30',
                  page.input_value('#lunchEnd'))
            check('체크가 켜져 있으면 입력 가능',
                  page.is_checked('#skipLunchExit') and page.is_enabled('#lunchStart') and page.is_enabled('#lunchEnd'))
            plan = page.inner_text('#autoPlan')
            check('요약에 11:30~13:30 표시', '11:30~13:30' in plan, plan.replace('\n', ' | ')[:200])
            check('체크박스 문구에도 11:30~13:30', '11:30~13:30' in page.inner_text('label:has(#skipLunchExit)'))
            page.screenshot(path=os.path.join(SHOTS, '40-lunch-range-setting.png'), full_page=True)

            page.fill('#lunchStart', '12:00')
            page.fill('#lunchEnd', '13:00')
            page.wait_for_timeout(500)
            saved = page.evaluate("JSON.parse(localStorage.getItem('ot.autoRecord.v1'))")
            check('12:00~13:00 저장', saved.get('lunchStart') == '12:00' and saved.get('lunchEnd') == '13:00',
                  json.dumps(saved, ensure_ascii=False))
            call = page.evaluate("window.__calls.filter(c=>c[0]==='syncAutoRecordSettings').pop()")
            check('네이티브에 12:00·13:00 동기화',
                  bool(call and call[1].get('lunchStart') == '12:00' and call[1].get('lunchEnd') == '13:00'),
                  json.dumps(call[1], ensure_ascii=False) if call else 'none')
            check('네이티브(가짜) 설정에도 반영',
                  page.evaluate("window.__fakeSettings().lunchStart") == '12:00'
                  and page.evaluate("window.__fakeSettings().lunchEnd") == '13:00')
            plan = page.inner_text('#autoPlan')
            check('요약이 12:00~13:00 으로 바뀜', '12:00~13:00' in plan and '11:30~13:30' not in plan,
                  plan.replace('\n', ' | ')[:200])
            check('경계 판정: 12:30 은 점심', page.evaluate("window.__ot.isLunchTime('12:30')") is True)
            check('경계 판정: 11:45 는 퇴근', page.evaluate("window.__ot.isLunchTime('11:45')") is False)
            check('경계 판정: 13:00 은 퇴근', page.evaluate("window.__ot.isLunchTime('13:00')") is False)
            page.wait_for_timeout(200)
            page.screenshot(path=os.path.join(SHOTS, '41-lunch-range-1200.png'), full_page=True)

            # --- 2) 잘못된 입력: 시작이 종료보다 늦음 ---
            page.fill('#lunchStart', '14:00')
            page.wait_for_timeout(400)
            check('잘못된 시간: 안내 표시', page.is_visible('#lunchError'))
            msg = page.inner_text('#lunchError')
            check('잘못된 시간: 안내 문구', '시작은 종료보다 빨라야' in msg, msg)
            saved = page.evaluate("JSON.parse(localStorage.getItem('ot.autoRecord.v1'))")
            check('잘못된 시간: 저장하지 않음(이전 12:00~13:00 유지)',
                  saved.get('lunchStart') == '12:00' and saved.get('lunchEnd') == '13:00',
                  json.dumps(saved, ensure_ascii=False))
            check('잘못된 시간: 네이티브도 이전 값 유지',
                  page.evaluate("window.__fakeSettings().lunchStart") == '12:00',
                  page.evaluate("window.__fakeSettings().lunchStart"))
            check('잘못된 시간: 입력칸은 사용자가 넣은 값 그대로', page.input_value('#lunchStart') == '14:00')
            check('잘못된 시간: 요약은 이전 시간대', '12:00~13:00' in page.inner_text('#autoPlan'))

            page.fill('#lunchEnd', '14:30')
            page.wait_for_timeout(400)
            check('고친 뒤: 안내 사라짐', not page.is_visible('#lunchError'))
            saved = page.evaluate("JSON.parse(localStorage.getItem('ot.autoRecord.v1'))")
            check('고친 뒤: 14:00~14:30 저장', saved.get('lunchStart') == '14:00' and saved.get('lunchEnd') == '14:30',
                  json.dumps(saved, ensure_ascii=False))

            # 시작 = 종료
            page.fill('#lunchEnd', '14:00')
            page.wait_for_timeout(400)
            check('시작=종료: 안내 표시', page.is_visible('#lunchError')
                  and '같아요' in page.inner_text('#lunchError'), page.inner_text('#lunchError'))
            check('시작=종료: 저장하지 않음',
                  page.evaluate("JSON.parse(localStorage.getItem('ot.autoRecord.v1')).lunchEnd") == '14:30')

            # --- 3) 체크 해제/켜기 ---
            page.uncheck('#skipLunchExit')
            page.wait_for_timeout(400)
            check('체크 해제: 시작 입력칸 잠김', page.is_disabled('#lunchStart'))
            check('체크 해제: 종료 입력칸 잠김', page.is_disabled('#lunchEnd'))
            check('체크 해제: 안내 문구 정리', not page.is_visible('#lunchError'))
            check('체크 해제: 저장된 시간대는 유지',
                  page.evaluate("JSON.parse(localStorage.getItem('ot.autoRecord.v1')).lunchStart") == '14:00')
            check('체크 해제: 요약은 꺼짐', '꺼짐' in page.inner_text('#autoPlan'))
            page.check('#skipLunchExit')
            page.wait_for_timeout(400)
            check('다시 켜면 입력칸 열림', page.is_enabled('#lunchStart') and page.is_enabled('#lunchEnd'))
            check('다시 켜면 시간대 복원', page.input_value('#lunchStart') == '14:00'
                  and page.input_value('#lunchEnd') == '14:30')

            # --- 4) 새로 고침 후에도 유지 ---
            page.reload(wait_until='load')
            page.wait_for_timeout(900)
            page.click('#settingsTab')
            page.wait_for_timeout(400)
            check('새로 고침: 14:00~14:30 유지',
                  page.input_value('#lunchStart') == '14:00' and page.input_value('#lunchEnd') == '14:30',
                  page.input_value('#lunchStart') + '~' + page.input_value('#lunchEnd'))
            check('새로 고침: 요약도 14:00~14:30', '14:00~14:30' in page.inner_text('#autoPlan'))
            ctx.close()

            # --- 5) 앱이 꺼져 있던 동안의 자동 퇴근 큐도 설정 시간대로 거름 ---
            ctx2, page2 = new_context(
                browser, errors,
                auto_settings={'clockIn': False, 'clockOut': True, 'skipLunch': True,
                               'lunchStart': '12:00', 'lunchEnd': '13:00'},
                records={TODAY: {'startTime': '08:30', 'actualEnd': '', 'regularStart': '08:30',
                                 'regularEnd': '17:30', 'memo': '', 'overtime': 0}},
                seed=[{"id": "lunch-out-1230", "date": TODAY, "type": "out", "time": "12:30",
                       "epoch": 1795909800000.0},
                      {"id": "evening-out-1410", "date": TODAY, "type": "out", "time": "14:10",
                       "epoch": 1795916400000.0}])
            page2.goto(URL, wait_until='load')
            page2.wait_for_timeout(1200)
            rec = page2.evaluate(f'window.__ot.records["{TODAY}"]')
            check('큐: 설정 시간대 12:30 은 자동 퇴근 안 함',
                  not rec or rec.get('actualEnd') != '12:30', json.dumps(rec, ensure_ascii=False))
            check('큐: 14:10 은 자동 퇴근 기록', bool(rec) and rec.get('actualEnd') == '14:10',
                  json.dumps(rec, ensure_ascii=False))
            ack = page2.evaluate("window.__calls.filter(c=>c[0]==='ackAutoRecords').pop()")
            ids = ack[1].get('ids', []) if ack else []
            check('큐: 두 건 모두 큐에서 정리', 'lunch-out-1230' in ids and 'evening-out-1410' in ids,
                  json.dumps(ack[1], ensure_ascii=False) if ack else 'none')
            ctx2.close()

            check('자바스크립트 오류 없음', not errors, ' / '.join(errors[:3]))
            browser.close()
    finally:
        httpd.shutdown()


def main():
    os.makedirs(SHOTS, exist_ok=True)
    pure_checks()
    static_checks()
    headless()
    failed = [r for r in results if not r[1]]
    print('\n' + '=' * 60)
    print(f'{len(results) - len(failed)}/{len(results)} 통과')
    for name, _, detail in failed:
        print(f'  실패: {name} — {detail}')
    print('=' * 60)
    return 0 if not failed else 1


if __name__ == '__main__':
    raise SystemExit(main())
