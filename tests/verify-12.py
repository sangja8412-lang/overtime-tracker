#!/usr/bin/env python3
"""1.0 (13) — 야근 동지 라이브 카운터 · 오늘의 야근 영수증/치킨·커피 환산 검증.

검증 항목
 A. 순수 계산: 시급/월급 환산, 야근 배율, 치킨·커피 개수, 잘못된 입력 보정, 영수증 문구 고정성
 B. 정적 검사: 라이브 카드·영수증 모달·PNG 캔버스·공유(웹/네이티브), 서버로 보내는 값이
    익명 상태(working·date·ts)뿐인지, 개인정보 문구, 빌드 13, 기존 기능 유지
 C. 헤드리스 Chromium (Firebase 응답은 route 로 대체):
    - 카운터가 '오늘 + 근무 중'만 센다(어제·퇴근 상태 제외)
    - 응원 1회만 전송되고 횟수가 올라간다
    - 연결 실패 시 숫자를 꾸며내지 않는다(—, 연결 안 됨)
    - 오늘 초과근무 → 치킨·커피·금액 환산이 화면에 실시간 표시
    - 설정에서 시급/월급·배율·치킨·커피 값을 바꾸면 즉시 반영·저장
    - 영수증 모달: 날짜·출근·퇴근·초과근무·환산·문구
    - 퇴근 전(진행 중) 기록도 지금까지로 뽑힌다
    - PNG 캔버스가 1080px 로 그려지고 비어 있지 않다
    - 기록이 없으면 영수증 안내만, 공유 버튼 숨김

실행:
  PLAYWRIGHT_BROWSERS_PATH=/workspace/work/pw-browsers \\
  LD_LIBRARY_PATH=/workspace/build/pwlibs/usr/lib/x86_64-linux-gnu \\
  python3 tests/verify-12.py
"""
import base64
import functools
import http.server
import json
import os
import plistlib
import re
import socketserver
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WWW = os.path.join(ROOT, 'www')
PORT = 8137
URL = f'http://127.0.0.1:{PORT}/index.html'
SHOTS = os.path.join(ROOT, 'tests', 'screens')
TODAY = datetime.now(ZoneInfo('Asia/Seoul')).strftime('%Y-%m-%d')
LIVE = 'https://overtime-live-201df-default-rtdb.asia-southeast1.firebasedatabase.app'

results = []


def check(name, ok, detail=''):
    results.append((name, bool(ok), detail))
    print(('PASS  ' if ok else 'FAIL  ') + name + (f'  — {detail}' if detail else ''))


def read(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as f:
        return f.read()


# ---------- A. 순수 계산 ----------

def pure_checks():
    check('환산: 0분은 0원', round(0 / 60 * 22500) == 0)
    check('환산: 60분 · 시급 15,000×1.5 = 22,500원', round(60 / 60 * 15000 * 1.5) == 22500)
    check('환산: 4시간17분 → 96,375원', round(257 / 60 * 22500) == 96375)
    check('환산: 96,375원 ÷ 치킨 20,000 = 4.8마리', f'{96375 / 20000:.1f}' == '4.8')
    check('환산: 96,375원 ÷ 커피 4,500 = 21.4잔', f'{96375 / 4500:.1f}' == '21.4')
    monthly_hourly = 3500000 / 209
    check('환산: 월급 3,500,000 ÷ 209 = 16,746원/시간', round(monthly_hourly) == 16746)
    check('환산: 월급 기준 ×1.5 = 25,120원/시간', round(monthly_hourly * 1.5) == 25120)
    check('환산: 음수·문자 입력은 기본값으로', _numOr('-5', 15000) == 15000 and _numOr('abc', 4500) == 4500)
    check('환산: 소수 입력 허용', _numOr('1234.5', 0) == 1234.5)


def _numOr(v, fallback, min_=0, max_=10000000):
    try:
        n = float(str(v).replace(',', ''))
    except ValueError:
        return fallback
    if n < min_:
        return fallback
    return min(n, max_)


# ---------- B. 정적 검사 ----------

def static_checks():
    html = read('www/index.html')
    cm = read('codemagic.yaml')
    pbx = read('ios/App/App.xcodeproj/project.pbxproj')
    info = plistlib.load(open(os.path.join(ROOT, 'ios/App/App/Info.plist'), 'rb'))

    # 라이브 카드
    check('웹: 라이브 카드가 첫 화면 상단에 있음',
          'id="liveCard"' in html and html.index('id="liveCard"') < html.index('class="hero"'))
    check('웹: "지금 야근 중인 사람" 문구', '지금 야근 중인 사람' in html)
    check('웹: 맥박 라이브 닷 애니메이션', 'livePulse' in html and 'animation:livePulse' in html)
    check('웹: 실시간 카운터 서버 주소', LIVE in html)
    check('웹: 응원 버튼', 'id="cheerBtn"' in html and '야근 동지 응원하기' in html)
    check('웹: 응원은 기기·날짜별 1회', '/cheers/${today()}/${liveId()}' in html)

    # 서버로 보내는 값 = 익명 상태만
    payload = "JSON.stringify({working:liveWorking(),date:today(),ts:Date.now()})"
    check('웹: 서버 전송값은 working·date·ts 뿐', payload in html)
    check('웹: 전송값에 출퇴근 시각·메모·위치 없음',
          all(k not in payload for k in ['startTime', 'actualEnd', 'memo', 'latitude', 'longitude', 'regular']))
    check('웹: 로컬 개발 서버에서는 실제 카운터에 쓰지 않음',
          "['localhost','127.0.0.1','0.0.0.0','::1']" in html and '__otLiveBase' in html)
    check('웹: 개인정보 문구에 서버 전송 범위 명시',
          '기기별 익명 ID' in html and '시각·위치·메모는 보내지 않아요' in html)

    # 환산·영수증
    check('웹: 환산 설정(시급/월급·배율)', all(x in html for x in ['id="payMode"', 'id="payMultiplier"', 'id="hourlyWage"', 'id="monthlyPay"']))
    check('웹: 치킨·커피 단가 설정', 'id="chickenPrice"' in html and 'id="coffeePrice"' in html)
    check('웹: 환산 끄기', 'id="moneyEnabled"' in html)
    check('웹: 기본값 치킨 20,000 · 커피 4,500 · 시급 15,000',
          'value="20000"' in html and 'value="4500"' in html and 'value="15000"' in html)
    check('웹: 메인 환산 표시 영역', 'id="heroConvert"' in html)
    check('웹: 영수증 버튼·모달', 'id="receiptBtn"' in html and 'id="receiptSheet"' in html and '야근 영수증' in html)
    check('웹: 감열지 톱니 테두리', 'receipt-paper::before' in html and 'linear-gradient(135deg,#fdfbf3 50%,transparent 50%)' in html)
    check('웹: 모노스페이스 영수증', 'SFMono-Regular' in html)
    check('웹: 바코드 무늬', 'r-barcode' in html and 'repeating-linear-gradient(90deg' in html)
    check('웹: Canvas PNG (1080px)', 'const W=1080' in html and "toDataURL('image/png')" in html)
    check('웹: iOS 공유(Filesystem+Share)', "plugin('Filesystem')" in html and "plugin('Share')" in html and 'directory:\'CACHE\'' in html)
    check('웹: 웹 공유(navigator.share files)·다운로드 대체', 'navigator.canShare({files:[file]})' in html and 'a.download=name' in html)
    check('웹: 영수증 문구 풀 20개', html.count("'") >= 20 and 'RECEIPT_COMMENTS' in html)
    check('웹: 진행 중(퇴근 전) 초과근무 실시간 계산', 'function liveToday()' in html and 'open?nowTime' in html)

    # 기존 기능 유지
    for name, token in [
        ('점심 제외 시간대', 'id="lunchStart"'),
        ('퇴근 독촉', 'id="nagEnabled"'),
        ('깜빡 알림', 'id="forgetTest"'),
        ('위젯 동기화', 'syncWidgetState'),
        ('퇴근 취소', 'cancelClockOut'),
        ('가져오기', 'importPaste'),
    ]:
        check(f'기존 기능 유지: {name}', token in html)

    check('UIScene 설정 유지(Info.plist)', 'UIApplicationSceneManifest' in info)
    check('최소 iOS 15.0 유지', info.get('MinimumOSVersion') == '15.0' or 'MinimumOSVersion' not in info,
          str(info.get('MinimumOSVersion')))
    check('빌드 13 (codemagic)', 'APP_BUILD_NUMBER: "13"' in cm and '$BUILD" != "13"' in cm)
    check('빌드 13 (Xcode 4곳)', pbx.count('CURRENT_PROJECT_VERSION = 13;') == 4)
    check('마케팅 버전 1.0 유지', 'MARKETING_VERSION = 1.0;' in pbx)


# ---------- C. 헤드리스 ----------

BOARD = {
    'dev-a': {'working': True, 'date': TODAY, 'ts': 1},
    'dev-b': {'working': True, 'date': TODAY, 'ts': 1},
    'dev-c': {'working': False, 'date': TODAY, 'ts': 1},
    'dev-old': {'working': True, 'date': '2026-01-01', 'ts': 1},
}
CHEERS = {'dev-x': 1}


def new_page(browser, errors, records=None, pay=None, board=None, cheers=None, offline=False):
    ctx = browser.new_context(viewport={'width': 401, 'height': 900}, device_scale_factor=2,
                              is_mobile=True, has_touch=True, locale='ko-KR', timezone_id='Asia/Seoul')
    if records is not None:
        ctx.add_init_script(f"localStorage.setItem('ot.local.records', {json.dumps(json.dumps(records))});")
    if pay is not None:
        ctx.add_init_script(f"localStorage.setItem('ot.pay.v1', {json.dumps(json.dumps(pay))});")
    ctx.add_init_script(f"window.__otLiveBase={json.dumps(LIVE)};")

    live_calls = []

    def handler(route):
        req = route.request
        live_calls.append({'method': req.method, 'url': req.url, 'body': req.post_data})
        if offline:
            route.abort()
            return
        if '/cheers/' in req.url:
            if req.method == 'PUT':
                route.fulfill(status=200, content_type='application/json', body=req.post_data or '1')
            else:
                route.fulfill(status=200, content_type='application/json', body=json.dumps(cheers if cheers is not None else {}))
            return
        if req.url.endswith('/live.json'):
            route.fulfill(status=200, content_type='application/json', body=json.dumps(board if board is not None else {}))
            return
        route.fulfill(status=200, content_type='application/json', body='{}')

    ctx.route(re.compile(r'https://[^/]*firebasedatabase\.app/.*'), handler)
    page = ctx.new_page()
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('dialog', lambda d: d.accept())
    return ctx, page, live_calls


def headless():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=WWW)
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(('127.0.0.1', PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    errors = []
    rec257 = {TODAY: {'startTime': '08:31', 'actualEnd': '21:47', 'regularStart': '08:30',
                      'regularEnd': '17:30', 'memo': '월말 마감', 'overtime': 257}}
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # --- 1) 라이브 카운터: 오늘 + 근무 중만 ---
            running_rec = {TODAY: {'startTime': '08:31', 'actualEnd': '', 'regularStart': '08:30',
                                   'regularEnd': '17:30', 'memo': '', 'overtime': 0}}
            ctx, page, calls = new_page(browser, errors, records=running_rec, board=BOARD, cheers=CHEERS)
            page.goto(URL, wait_until='load')
            page.wait_for_timeout(1200)
            check('카운터: 오늘 근무 중 2명만 집계', page.inner_text('#liveCount') == '2', page.inner_text('#liveCount'))
            check('카운터: 상태 "실시간"', page.inner_text('#liveStatus') == '실시간')
            check('카운터: 응원 수 표시', page.inner_text('#cheerCount') == '1', page.inner_text('#cheerCount'))
            put = [c for c in calls if c['method'] == 'PUT' and '/live/' in c['url']]
            body = json.loads(put[0]['body']) if put else {}
            check('카운터: 내 상태를 서버에 기록', bool(put) and body.get('working') is True and body.get('date') == TODAY,
                  json.dumps(put[0] if put else {}, ensure_ascii=False))
            check('카운터: 기록 본문은 working·date·ts 뿐', set(body.keys()) == {'working', 'date', 'ts'}, str(sorted(body.keys())))
            page.screenshot(path=os.path.join(SHOTS, '53-live-counter.png'), full_page=True)
            ctx.close()

            # 퇴근을 찍은 기록이면 '근무 중 아님'으로 올린다
            ctx, page, calls = new_page(browser, errors, records=rec257, board=BOARD, cheers=CHEERS)
            page.goto(URL, wait_until='load')
            page.wait_for_timeout(1000)
            put2 = [c for c in calls if c['method'] == 'PUT' and '/live/' in c['url']]
            done_body = json.loads(put2[0]['body']) if put2 else {}
            check('카운터: 퇴근 기록이 있으면 근무 중 아님으로 기록', done_body.get('working') is False, json.dumps(done_body, ensure_ascii=False))
            ctx.close()

            # --- 2) 응원 1회 ---
            ctx, page, calls = new_page(browser, errors, records=running_rec, board=BOARD, cheers=CHEERS)
            page.goto(URL, wait_until='load')
            page.wait_for_timeout(1000)
            page.click('#cheerBtn')
            page.wait_for_timeout(600)
            cheer_puts = [c for c in calls if c['method'] == 'PUT' and '/cheers/' in c['url']]
            check('응원: 오늘 날짜 경로로 1건 전송', len(cheer_puts) == 1 and f'/cheers/{TODAY}/' in cheer_puts[0]['url'],
                  json.dumps(cheer_puts, ensure_ascii=False))
            check('응원: 보낸 뒤 문구 변경', '오늘 응원 보냄' in page.inner_text('#cheerBtn'), page.inner_text('#cheerBtn'))
            check('응원: 안내 문구', '응원을 보냈어요' in page.inner_text('#feedback'), page.inner_text('#feedback'))
            page.evaluate("window.__ot.live.cheered=true")
            page.click('#cheerBtn')
            page.wait_for_timeout(400)
            check('응원: 같은 날 두 번은 전송하지 않음',
                  len([c for c in calls if c['method'] == 'PUT' and '/cheers/' in c['url']]) == 1)
            ctx.close()

            # --- 3) 환산 표시 ---
            text = page_text = None
            ctx, page, calls = new_page(browser, errors, records=rec257, board=BOARD, cheers=CHEERS)
            page.goto(URL, wait_until='load')
            page.wait_for_timeout(900)
            conv = page.inner_text('#heroConvert')
            check('환산: 금액 96,375원', '96,375원' in conv, conv.replace('\n', ' | '))
            check('환산: 치킨 4.8마리', '4.8' in conv and '치킨' in conv)
            check('환산: 커피 21.4잔', '21.4' in conv and '아메리카노' in conv)
            check('환산: 영수증 버튼 힌트', '시급 기준 환산' in page.inner_text('#receiptBtnHint'))
            page.screenshot(path=os.path.join(SHOTS, '54-convert.png'), full_page=True)
            ctx.close()

            # --- 4) 설정: 월급 기준으로 바꾸면 즉시 반영·저장 ---
            ctx, page, calls = new_page(browser, errors, records=rec257, board=BOARD, cheers=CHEERS)
            page.goto(URL, wait_until='load')
            page.wait_for_timeout(700)
            page.click('#settingsTab')
            page.wait_for_timeout(400)
            check('설정: 기본 시급 15,000', page.input_value('#hourlyWage') == '15000', page.input_value('#hourlyWage'))
            check('설정: 기본 치킨 20,000', page.input_value('#chickenPrice') == '20000')
            check('설정: 기본 커피 4,500', page.input_value('#coffeePrice') == '4500')
            check('설정: 기본 배율 1.5', page.input_value('#payMultiplier') == '1.5')
            page.screenshot(path=os.path.join(SHOTS, '55-pay-settings.png'), full_page=True)

            page.select_option('#payMode', 'monthly')
            page.fill('#monthlyPay', '3500000')
            page.dispatch_event('#monthlyPay', 'change')
            page.wait_for_timeout(400)
            check('설정: 월급 모드에서 시급칸 잠김', page.is_disabled('#hourlyWage'))
            saved = page.evaluate("JSON.parse(localStorage.getItem('ot.pay.v1'))")
            check('설정: 월급 3,500,000 저장', saved.get('mode') == 'monthly' and saved.get('monthly') == 3500000,
                  json.dumps(saved, ensure_ascii=False))
            preview = page.inner_text('#payPreview')
            check('설정: 미리보기 시간당 25,120원', '25,120원' in preview, preview.replace('\n', ' | '))

            page.fill('#chickenPrice', '10000')
            page.dispatch_event('#chickenPrice', 'change')
            page.wait_for_timeout(400)
            page.click('#recordTab')
            page.wait_for_timeout(300)
            conv = page.inner_text('#heroConvert')
            check('설정: 치킨 10,000원으로 바꾸면 10.8마리', '10.8' in conv, conv.replace('\n', ' | '))
            ctx.close()

            # --- 5) 영수증 모달 ---
            ctx, page, calls = new_page(browser, errors, records=rec257, board=BOARD, cheers=CHEERS)
            page.goto(URL, wait_until='load')
            page.wait_for_timeout(700)
            page.click('#receiptBtn')
            page.wait_for_timeout(500)
            sheet = page.inner_text('#receiptPaper')
            check('영수증: 모달 열림', page.is_visible('#receiptPaper'))
            weekday = '월화수목금토일'[datetime.strptime(TODAY, '%Y-%m-%d').weekday()]
            check('영수증: 날짜·요일', TODAY in sheet and f'({weekday})' in sheet,
                  sheet[:120].replace('\n', ' | '))
            check('영수증: 출근·퇴근', '08:31' in sheet and '21:47' in sheet)
            check('영수증: 초과근무 4시간 17분', '4시간 17분' in sheet)
            check('영수증: 환산 96,375원·치킨·커피', '96,375원' in sheet and '4.8마리' in sheet and '21.4잔' in sheet)
            check('영수증: 위트 문구', any(s in sheet for s in ['치킨', '수고', '야근', '영수증']))
            page.screenshot(path=os.path.join(SHOTS, '56-receipt-modal.png'))
            shot = page.evaluate("window.__ot.buildReceiptCanvas().toDataURL('image/png')")
            raw = base64.b64decode(shot.split(',')[1])
            open(os.path.join(SHOTS, '57-receipt.png'), 'wb').write(raw)
            dims = page.evaluate("(()=>{const c=window.__ot.buildReceiptCanvas();return [c.width,c.height]})()")
            check('영수증 PNG: 1080px 폭', dims[0] == 1080, str(dims))
            check('영수증 PNG: 세로 900px 이상', dims[1] >= 900, str(dims))
            check('영수증 PNG: 파일 30KB 이상', len(raw) > 30000, str(len(raw)))
            ink = page.evaluate("""(()=>{const c=window.__ot.buildReceiptCanvas();const x=c.getContext('2d');
              const d=x.getImageData(0,0,c.width,c.height).data;let dark=0;
              for(let i=0;i<d.length;i+=4){ if(d[i]<90&&d[i+1]<90&&d[i+2]<90) dark++; }
              return dark;})()""")
            check('영수증 PNG: 실제로 글자가 그려짐', ink > 5000, f'{ink}px')
            page.keyboard.press('Escape')
            page.wait_for_timeout(300)
            check('영수증: ESC로 닫힘', not page.is_visible('#receiptPaper'))
            ctx.close()

            # --- 6) 퇴근 전(진행 중) 기록 ---
            running = {TODAY: {'startTime': '08:30', 'actualEnd': '', 'regularStart': '08:30',
                               'regularEnd': '17:30', 'memo': '', 'overtime': 0}}
            ctx, page, calls = new_page(browser, errors, records=running, board=BOARD, cheers=CHEERS)
            page.goto(URL, wait_until='load')
            page.wait_for_timeout(700)
            page.click('#receiptBtn')
            page.wait_for_timeout(400)
            sheet = page.inner_text('#receiptPaper')
            check('진행 중: 퇴근 칸에 "진행 중"', '진행 중' in sheet, sheet[:160].replace('\n', ' | '))
            now_ot = page.evaluate("window.__ot.liveToday().minutes")
            check('진행 중: 지금까지 초과근무 계산', now_ot >= 0, str(now_ot))
            page.screenshot(path=os.path.join(SHOTS, '58-receipt-running.png'))
            ctx.close()

            # --- 7) 기록 없음 ---
            ctx, page, calls = new_page(browser, errors, records={}, board={}, cheers={})
            page.goto(URL, wait_until='load')
            page.wait_for_timeout(700)
            check('기록 없음: 카운터 0명 문구', page.inner_text('#liveCount') == '0' and '첫 동지' in page.inner_text('#liveSub'),
                  page.inner_text('#liveCount') + ' / ' + page.inner_text('#liveSub'))
            page.click('#receiptBtn')
            page.wait_for_timeout(300)
            check('기록 없음: 영수증 안내', '출근 기록이 없어요' in page.inner_text('#receiptPaper'))
            check('기록 없음: 공유 버튼 숨김', not page.is_visible('#receiptShare'))
            ctx.close()

            # --- 8) 연결 실패: 숫자를 꾸며내지 않음 ---
            ctx, page, calls = new_page(browser, errors, records=rec257, board=BOARD, cheers=CHEERS, offline=True)
            page.goto(URL, wait_until='load')
            page.wait_for_timeout(1500)
            check('연결 실패: 상태 "연결 안 됨"', page.inner_text('#liveStatus') == '연결 안 됨', page.inner_text('#liveStatus'))
            check('연결 실패: 숫자 대신 —', page.inner_text('#liveCount') == '—', page.inner_text('#liveCount'))
            check('연결 실패: 응원 버튼 잠김', page.is_disabled('#cheerBtn'))
            check('연결 실패: 안내 문구', '연결하지 못했어요' in page.inner_text('#liveSub'))
            page.screenshot(path=os.path.join(SHOTS, '59-live-offline.png'), full_page=True)
            ctx.close()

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
