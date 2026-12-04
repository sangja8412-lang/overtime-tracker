#!/usr/bin/env python3
"""1.0 (13) — 히어로 카드 야근 환산 배지 잘림/겹침 수정 검증.

검증 항목
 A. 정적 검사: 배지 알약이 줄바꿈·폭 제한을 갖고(white-space:normal·max-width:100%),
    히어로 왼쪽 열에 min-width:0 이 있어 카피바라 이미지 쪽으로 넘치지 않으며,
    0분 문구가 두 알약으로 나뉘고, 빌드 13 으로 올라갔는지
 B. 헤드리스 Chromium 375×667 · 390×844 두 뷰포트 × 상태 4가지
    (기록 없음 · 퇴근 완료 0분 · 진행 중 0분 · 진행 중 초과근무 + 퇴근 완료 4시간 17분)
    - 히어로 왼쪽 열의 모든 보이는 요소가 카피바라 이미지 왼쪽 경계를 넘지 않는다(겹침 0)
    - 요소가 가로로 잘리지 않는다(scrollWidth > clientWidth 0건)
    - 페이지·히어로 카드가 가로로 넘치지 않는다
    - 배지 문구가 상태에 맞게 나온다

실행:
  PLAYWRIGHT_BROWSERS_PATH=/workspace/work/pw-browsers \\
  LD_LIBRARY_PATH=/workspace/build/pwlibs/usr/lib/x86_64-linux-gnu \\
  python3 tests/verify-13.py
"""
import functools
import http.server
import json
import os
import plistlib
import re
import socketserver
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WWW = os.path.join(ROOT, 'www')
PORT = 8157
URL = f'http://127.0.0.1:{PORT}/index.html'
SHOTS = os.path.join(ROOT, 'tests', 'screens')
TODAY = '2026-12-05'
LIVE = 'https://overtime-live-201df-default-rtdb.asia-southeast1.firebasedatabase.app'

results = []


def check(name, ok, detail=''):
    results.append((name, bool(ok), detail))
    print(('PASS  ' if ok else 'FAIL  ') + name + (f'  — {detail}' if detail else ''))


def read(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as f:
        return f.read()


# ---------- A. 정적 검사 ----------

def static_checks():
    html = read('www/index.html')
    cm = read('codemagic.yaml')
    pbx = read('ios/App/App.xcodeproj/project.pbxproj')
    info = plistlib.load(open(os.path.join(ROOT, 'ios/App/App/Info.plist'), 'rb'))

    convert_rule = re.search(r'\.convert\{([^}]*)\}', html)
    check('.convert 규칙 존재', bool(convert_rule))
    check('.convert 에 min-width:0', bool(convert_rule) and 'min-width:0' in convert_rule.group(1),
          convert_rule.group(1) if convert_rule else '')
    span_rule = re.search(r'\.convert span\{([^}]*)\}', html)
    span = span_rule.group(1) if span_rule else ''
    check('.convert span 줄바꿈 허용(white-space:normal)', 'white-space:normal' in span, span)
    check('.convert span 가로 잘림 방지(max-width:100%·overflow-wrap)', 'max-width:100%' in span and 'overflow-wrap:anywhere' in span, span)
    check('.convert span nowrap 제거', 'white-space:nowrap' not in span)
    check('히어로 왼쪽 열 min-width:0', re.search(r'\.hero>div:first-child[^{]*\{[^}]*min-width:0', html) is not None)
    check('.hero .split 도 min-width:0', '.hero .split span{min-width:0}' in html)
    check('히어로는 2열 그리드 + minmax(0,1fr) 유지',
          'grid-template-columns:minmax(0,1fr) 39%' in html)
    check('0분 배지가 두 알약(야근 0분 · 치킨 0마리)',
          "'<span>🌙 오늘 야근 0분</span><span>🍗 아직은 치킨 0마리</span>'" in html)
    check('0분 예전 긴 한 줄 문구 제거', '아직은 치킨 0.0마리' not in html)
    check('진행 중·퇴근 완료 배지 유지(금액·치킨·커피·실시간)',
          all(t in html for t in ['어치</span>', '치킨 <b>', '아메리카노 <b>', '⏱ 실시간']))
    check('빌드 13 (codemagic)', 'APP_BUILD_NUMBER: "13"' in cm and '$BUILD" != "13"' in cm)
    check('빌드 13 (Xcode 4곳)', pbx.count('CURRENT_PROJECT_VERSION = 13;') == 4)
    check('마케팅 버전 1.0 유지', 'MARKETING_VERSION = 1.0;' in pbx)
    check('최소 iOS 15.0 유지', info.get('MinimumOSVersion') == '15.0' or 'MinimumOSVersion' not in info,
          str(info.get('MinimumOSVersion')))


# ---------- B. 헤드리스 ----------

NO_RECORD = {}
ZERO = {TODAY: {'startTime': '08:30', 'actualEnd': '17:30', 'regularStart': '08:30',
                'regularEnd': '17:30', 'memo': '', 'overtime': 0}}
OPEN_ZERO = {TODAY: {'startTime': '08:31', 'actualEnd': '', 'regularStart': '08:30',
                     'regularEnd': '17:30', 'memo': '', 'overtime': 0}}
OPEN_OT = {TODAY: {'startTime': '08:31', 'actualEnd': '', 'regularStart': '08:30',
                   'regularEnd': '17:30', 'memo': '월말 마감', 'overtime': 0}}
DONE = {TODAY: {'startTime': '08:31', 'actualEnd': '21:47', 'regularStart': '08:30',
                'regularEnd': '17:30', 'memo': '월말 마감', 'overtime': 257}}

STATES = [
    ('no-record', NO_RECORD, None, '60-hero-{w}-no-record'),
    ('zero', ZERO, None, '61-hero-{w}-zero'),
    ('open-zero', OPEN_ZERO, '2026-12-05T09:10:00', '62-hero-{w}-open-zero'),
    ('open-ot', OPEN_OT, '2026-12-05T21:10:00', '63-hero-{w}-open-ot'),
    ('done', DONE, None, '64-hero-{w}-done'),
]

MEASURE = """() => {
  const hero=document.querySelector('.hero');
  const left=hero.firstElementChild;
  const imgEl=hero.querySelector('.mascot');
  const img=imgEl.getBoundingClientRect();
  const box=document.getElementById('heroConvert');
  const bad=[];
  const all=[left, ...left.querySelectorAll('*')];
  for(let i=0;i<all.length;i++){
    const el=all[i];
    if(el.hidden) continue;
    const cs=getComputedStyle(el);
    if(cs.display==='none'||cs.visibility==='hidden') continue;
    const b=el.getBoundingClientRect();
    if(!b.width) continue;
    const tag=el.tagName.toLowerCase()+(el.id?'#'+el.id:'')+(el.className&&typeof el.className==='string'?'.'+el.className.split(' ').join('.'):'');
    if(b.right > img.left + 0.5) bad.push({kind:'overlap',tag,text:(el.innerText||'').slice(0,40),right:+b.right.toFixed(1),imgLeft:+img.left.toFixed(1)});
    if(b.left < left.getBoundingClientRect().left - 0.5) bad.push({kind:'left-overflow',tag,right:+b.left.toFixed(1)});
    if(el.scrollWidth > el.clientWidth + 1) bad.push({kind:'clipped',tag,text:(el.innerText||'').slice(0,40),scrollW:el.scrollWidth,clientW:el.clientWidth});
  }
  const pills=[...box.querySelectorAll('span')].map(s=>({text:s.innerText, ...(b=>({l:+b.left.toFixed(1),r:+b.right.toFixed(1),w:+b.width.toFixed(1)}))(s.getBoundingClientRect())}));
  return {bad, pills, hidden:box.hidden, heroText:document.getElementById('heroOT').innerText,
          heroScrollW:hero.scrollWidth, heroClientW:hero.clientWidth,
          docScrollW:document.documentElement.scrollWidth, innerW:window.innerWidth};
}"""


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
            for w, h in [(375, 667), (390, 844)]:
                for label, rec, clock, shot_tpl in STATES:
                    ctx = browser.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2,
                                              is_mobile=True, has_touch=True, locale='ko-KR',
                                              timezone_id='Asia/Seoul')
                    ctx.add_init_script(f"localStorage.setItem('ot.local.records', {json.dumps(json.dumps(rec))});")
                    ctx.add_init_script(f"window.__otLiveBase={json.dumps(LIVE)};")
                    ctx.route(re.compile(r'https://[^/]*firebasedatabase\.app/.*'),
                              lambda route: route.fulfill(status=200, content_type='application/json', body='{}'))
                    page = ctx.new_page()
                    page.on('pageerror', lambda e: errors.append(str(e)))
                    if clock:
                        page.clock.install(time=clock)
                    page.goto(URL, wait_until='load')
                    page.wait_for_timeout(700)
                    m = page.evaluate(MEASURE)
                    tag = f'{w}×{h} {label}'
                    check(f'{tag}: 겹침·잘림 0건', not m['bad'], json.dumps(m['bad'], ensure_ascii=False))
                    check(f'{tag}: 히어로 카드 가로 넘침 없음', m['heroScrollW'] <= m['heroClientW'] + 1,
                          f"{m['heroScrollW']} > {m['heroClientW']}")
                    check(f'{tag}: 페이지 가로 스크롤 없음', m['docScrollW'] <= m['innerW'] + 1,
                          f"{m['docScrollW']} > {m['innerW']}")
                    if label in ('no-record', 'zero'):
                        check(f'{tag}: 0분 배지 두 알약 표시',
                              not m['hidden'] and [x['text'] for x in m['pills']] == ['🌙 오늘 야근 0분', '🍗 아직은 치킨 0마리'],
                              str([x['text'] for x in m['pills']]))
                        check(f'{tag}: 히어로 초과근무 0시간 0분', m['heroText'].replace(' ', '') == '0시간0분', m['heroText'])
                    if label == 'open-ot':
                        texts = [x['text'] for x in m['pills']]
                        check(f'{tag}: 진행 중 금액·치킨·커피·실시간 표시',
                              any('82,500원' in t for t in texts) and any('치킨 4.1' in t for t in texts)
                              and any('18.3' in t for t in texts) and any('실시간' in t for t in texts),
                              str(texts))
                    if label == 'done':
                        texts = [x['text'] for x in m['pills']]
                        check(f'{tag}: 퇴근 완료 96,375원·4.8마리·21.4잔',
                              any('96,375원' in t for t in texts) and any('4.8' in t for t in texts)
                              and any('21.4' in t for t in texts) and not any('실시간' in t for t in texts),
                              str(texts))
                    page.screenshot(path=os.path.join(SHOTS, shot_tpl.format(w=w) + '.png'))
                    page.locator('.hero').screenshot(
                        path=os.path.join(SHOTS, shot_tpl.format(w=w) + '-card.png'))
                    ctx.close()
            check('페이지 오류 없음', not errors, '; '.join(errors[:3]))
            browser.close()
    except Exception as e:  # noqa: BLE001
        check('헤드리스 실행', False, f'{type(e).__name__}: {e}')
        raise


def main():
    os.makedirs(SHOTS, exist_ok=True)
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
