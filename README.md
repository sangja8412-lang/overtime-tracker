# 퇴근했니? — iOS 앱 (Capacitor + 네이티브 지오펜스)

기존 웹앱(v4, `main` 브랜치의 `index.html`)을 아이폰 앱으로 감싸고, **회사 반경 진입/이탈을 잠금 화면 알림으로 알려 주는** 네이티브 기능을 더한 버전입니다.
`main` 브랜치(웹앱/PWA)는 그대로 두고, 이 작업은 `ios-testflight` 브랜치에서만 이루어졌습니다.

## 구성

| 경로 | 설명 |
|---|---|
| `www/index.html` | 앱 웹 레이어. 기존 웹앱 기능(카피바라·골드 디자인, 즉시 출퇴근, 직접 입력·수정, 조기 출근/퇴근 후 초과근무, 달력, 월 합계, 엑셀 복사·CSV/JSON 저장) + 설정 탭 + 가져오기 + 알림 배너 |
| `native/geofence-commute/` | 로컬 Capacitor 플러그인 `GeofenceCommute` (Swift). `CLLocationManager` 영역 감시 + `UNUserNotificationCenter` 로컬 알림 |
| `ios/` | Capacitor iOS 프로젝트 (`com.kyeore.overtimetracker`) |
| `ios/App/OvertimeWidget/` | 홈·잠금화면 위젯 익스텐션 `OvertimeWidgetExtension` (`com.kyeore.overtimetracker.widget`) |
| `codemagic.yaml` | Codemagic 워크플로 (`ios-check` 시뮬레이터 빌드, `ios-release` TestFlight 업로드) |
| `resources/icon.png` | 앱 아이콘 원본(1024) — `office-capybara.webp`에서 생성 |

## 네이티브 플러그인 API (`GeofenceCommute`)

| 메서드 | 설명 |
|---|---|
| `getStatus()` | 위치 권한(always/whenInUse/denied/notDetermined), 알림 권한, 감시 여부, 저장된 회사 위치 |
| `requestLocationPermission()` | 위치 권한 요청(필요 시 '항상 허용' 승격 요청) |
| `requestNotificationPermission()` | 알림 권한 요청 |
| `getCurrentLocation()` | 현재 위도·경도 1회 조회 |
| `setGeofence({latitude, longitude, radius, label})` | 회사 위치 저장 + `CLCircularRegion` 감시 시작 |
| `clearGeofence()` | 감시 중지 + 저장 위치 삭제 |
| `getPendingAction()` | 앱이 꺼진 상태에서 알림을 눌렀을 때의 대기 payload (`type`, `timestamp`, `epoch`, `date`) |
| `clearDelivered()` | 알림 센터에 남은 알림 정리 |
| `testNotification({type, delay})` | 실제 이동 없이 같은 알림을 예약(알림 탭 → 입력 흐름 확인용) |
| `syncCommuteNag({date, clockIn, clockOut, regularEnd, enabled})` | 오늘 출퇴근 기록과 정규 퇴근시간을 넘겨 **퇴근 독촉 알림** 예약을 다시 맞춤 |
| `getNagStatus()` | 오늘의 독촉 상태(예약됨/출근 전/퇴근 완료/이탈/꺼짐)와 4회 문구·시각 |
| `testNagNotification({round, delay})` | 1분 뒤 오늘 문구로 독촉 알림 테스트 |
| `getForgetStatus()` | 오늘의 퇴근 기록 깜빡 알림 상태(예약됨/이탈 전/퇴근 완료/끝남/꺼짐)와 3회 문구·시각, 회사를 나선 시각 |
| `testForgetNotification({round, delay})` | 1분 뒤 오늘 문구로 깜빡 알림 테스트 |
| `syncAutoRecordSettings({autoClockIn, autoClockOut, skipLunchExit, lunchStart, lunchEnd})` | 자동 출퇴근 기록 설정과 점심 제외 시간대를 `UserDefaults` 에 즉시 저장(앱이 꺼져 있어도 지오펜스가 적용). `skipLunchExit` 기본값은 `true`, `lunchStart`·`lunchEnd` 기본값은 `11:30`·`13:30` |
| `getAutoRecordStatus()` | 자동 기록 설정, 오늘 기록한 시각, 아직 반영 안 된 대기 기록 |
| `getAutoRecords()` | 앱이 꺼져 있는 동안 만들어진 자동 기록 목록(가져가기만 하고 지우지 않음) |
| `ackAutoRecords({ids})` | 웹이 기록에 반영한 뒤 대기 큐에서 지움 |
| `syncWidgetState({payload})` | 오늘 기록 JSON을 App Group(`group.com.kyeore.overtimetracker`)에 쓰고 위젯 타임라인을 새로 고침 |
| `getWidgetRecords()` | 위젯 버튼에서 찍어 둔 기록 목록(가져가기만 하고 지우지 않음) |
| `ackWidgetRecords({ids})` | 웹이 기록에 반영한 뒤 위젯 대기 큐에서 지움 |
| `reloadWidget()` | 위젯 타임라인만 새로 고침 |
| `getWidgetStatus()` | App Group 사용 가능 여부, 오늘 위젯 상태(출근/퇴근 시각), 대기 건수 |
| 이벤트 `commuteAction` | 앱이 떠 있는 상태에서 알림을 눌렀을 때 전달 |
| 이벤트 `autoRecord` | 앱이 떠 있는 상태에서 자동 기록이 만들어졌을 때 전달 |

알림 payload에는 `type`(`in`/`out`)과 알림 발생 시각(`timestamp` ISO8601, `epoch` ms, `date` yyyy-MM-dd)이 들어갑니다.
탭하면 해당 날짜의 출퇴근 입력 화면이 열리고 **알림 시각이 기본값으로 채워지며**, `기록 저장`을 눌러야만 기록됩니다.
이미 그 날짜에 다른 시각이 기록되어 있으면 자동으로 덮어쓰지 않고 "알림 시각으로 변경" 버튼을 눌러야 바뀝니다.

## 빌드

```bash
npm install
npx cap sync ios      # www → ios/App/App/public, 플러그인/Podfile 갱신
```

서명 빌드는 Mac이 필요 없습니다. Codemagic `ios-release` 워크플로가
`npm install → cap sync → pod install → use-profiles → build-ipa → TestFlight 업로드`를 수행합니다.

## 데이터

출퇴근 기록은 `localStorage`(`ot.local.records`), 기본 시간은 `ot.local.settings`, 회사 위치는 `ot.geofence.v1` + iOS `UserDefaults`, 야근 환산 기준은 `ot.pay.v1` 에 저장됩니다.
유료 지도 API는 쓰지 않습니다. **1.0 (12)** 부터 메인 화면의 「지금 야근 중인 사람」 카운터만 Firebase Realtime Database(무료 Spark, `overtime-live`)를 씁니다.
그때 서버로 보내는 값은 기기별 익명 ID 아래 `{working: true|false, date, ts}` 뿐이고, **출퇴근 시각·회사 위치·메모·이름은 보내지 않습니다**. 로컬 개발 서버(127.0.0.1)에서는 실제 카운터에 쓰지 않습니다.

## 퇴근 독촉 알림

출근을 했는데 정규 퇴근시간(기본 17:30, 설정 탭에서 변경)이 지나도록 퇴근 기록이 없으면
**+1시간, +2시간, +3시간, +4시간에 1시간 간격으로 총 4회** 잠금 화면 알림을 보냅니다.

- 알림은 앱이 백그라운드·종료 상태여도 울리도록 `UNCalendarNotificationTrigger` 로 미리 예약합니다(앱을 꺼도 동작).
- 출근은 **앱의 출근 기록** 또는 **회사 반경 진입**(지오펜스, 앱이 꺼져 있어도)으로 판단합니다.
- 퇴근 기록을 저장하거나 회사 반경을 벗어나면 오늘 남은 독촉 알림을 **즉시 모두 취소**합니다.
- 이미 지난 회차는 건너뛰고 남은 회차만 예약하며, 자정을 넘는 회차는 만들지 않습니다.
- 알림을 누르면 앱이 열리고 **지금 시각**이 퇴근 칸에 채워집니다(저장은 사용자가 직접).

### 문구 200개

`CommuteNagCopy.swift` 에 4단계 × 50개 = **200개**가 들어 있고, 날짜 기반으로 골라
하루 4개(단계별 1개)가 서로 다르고 **매일 문구가 달라집니다**(50일이면 200개를 모두 사용).
날짜 인덱스는 2020-01-01 부터의 일수라서 하루만 넘어가도 항상 다른 문구가 나옵니다.

## 퇴근 기록 깜빡 알림

회사 반경을 **벗어났는데 오늘 퇴근 기록이 아직 없으면**, 이탈 시각을 기준으로
**+1시간, +2시간, +3시간에 1시간 간격으로 총 3회** 잠금 화면 알림을 보냅니다.

- 판단: 반경 이탈을 실제로 목격했고(앱이 꺼져 있어도 지오펜스가 깨워 줌), 오늘 **출근 기록이 있고 퇴근 기록이 비어 있을 때**만 예약합니다.
- 이탈하는 순간 기존 **야근 독촉 알림(+1~+4시간)은 취소**하고, 기존 "퇴근 기록할까요?" 알림과 함께 3회 알림을 예약합니다.
- **퇴근 기록을 저장하면 남은 3회는 즉시 취소**되고, 알림 센터에 남은 알림도 지워집니다. 다시 회사 반경에 들어와도 취소됩니다.
- 자정을 넘는 회차는 만들지 않습니다(21:30 이탈 → 22:30·23:30 2회, 23:00 이탈 → 예약 없음).
- 알림을 누르면 앱이 열리고 **회사를 나선 시각**이 퇴근 칸에 채워집니다(저장은 사용자가 직접).

### 문구 150개

`CommuteForgetCopy.swift` 에 3단계 × 50개 = **150개**가 들어 있고, 날짜 기반으로 골라
하루 3개(단계별 1개)가 서로 다르고 **매일 문구가 달라집니다**(50일이면 150개를 모두 사용).

## 자동 출퇴근 기록 (선택 기능, 기본 OFF)

설정 탭의 **자동 출퇴근 기록**에서 스위치를 따로 켜고 끌 수 있습니다. 자동 출근·자동 퇴근은 기본 **꺼짐**, 점심시간대 제외는 기본 **켜짐**입니다.

| 스위치 | 켰을 때 |
|---|---|
| 반경 진입 시 자동 출근 기록 | 오늘 출근 기록이 비어 있으면 진입 시각을 **출근으로 자동 저장**하고 `"HH:MM 출근이 자동으로 기록되었어요!"` 알림 |
| 반경 이탈 시 자동 퇴근 기록 | 오늘 출근 기록이 있고 퇴근이 비어 있으면 이탈 시각을 **퇴근으로 자동 저장**하고 `"HH:MM 퇴근이 자동으로 기록되었어요!"` 알림 + **야근 독촉·기록 깜빡 알림 3회 즉시 취소** |
| 점심시간대 자동 퇴근 제외 (시작·종료 직접 설정) | 정해 둔 시간대(기본 11:30~13:30)에 반경을 벗어나면(점심 먹으러 나가는 길) **자동 퇴근·대기 큐 적재·퇴근 깜빡 알림·야근 독촉 취소를 모두 하지 않습니다**. 기본 켜짐 |

- 이미 기록된 시각은 **절대 덮어쓰지 않습니다**. 자동 기록이 할 일이 없으면 조용히 넘어갑니다(확인 알림도 띄우지 않음).
- 스위치를 누르면 바로 `UserDefaults` 에 저장되어, 앱이 **백그라운드·완전 종료** 상태여도 지오펜스가 같은 규칙으로 기록합니다.
- 앱이 떠 있으면 그 자리에서 기록에 반영되고, 꺼져 있으면 `UserDefaults` 대기 큐에 넣었다가 앱을 열 때 자동으로 반영합니다(반영 후 큐에서 지움).
- 앱을 처음 켰을 때 확인되는 기준선(이미 반경 안/밖)은 이동이 아니므로 자동 기록하지 않습니다.
- 자동 기록 알림은 누를 동작이 없어, 눌러도 "기록할까요?" 배너가 뜨지 않고 앱만 열립니다.

## 홈·잠금화면 위젯 + 애플워치 알림 버튼 (1.0 빌드 8)

**위젯** (`ios/App/OvertimeWidget/`)
- 홈화면 **소형·중형**, 잠금화면 **원형·직사각형**. 오늘 상태(미출근 / 근무 중·출근시각 / 퇴근 완료·출근~퇴근)를 그대로 보여 줍니다.
- iOS 17+ 에서는 위젯 안의 **[출근 찍기] / [퇴근 찍기]** 버튼(`RecordCommuteIntent`)으로 앱을 열지 않고 바로 기록합니다. 이미 기록된 시각은 덮어쓰지 않습니다.
- 위젯 버튼으로 찍은 기록은 App Group 대기 큐(`widget_pending_records`)에 쌓이고, 앱을 열거나 포그라운드로 돌아오면 오늘 기록에 반영한 뒤 야근 독촉·기록 깜빡 알림까지 다시 맞춥니다.
- 앱에서 기록을 저장·자동기록·삭제하거나 정규 시간을 바꾸면 즉시 App Group 상태(`widget_state`)를 갱신하고 위젯을 새로 그립니다.

**애플워치·잠금화면 알림 액션 버튼**
- 출근 확인 알림은 카테고리 `COMMUTE_IN` → **[출근 찍기]** [기록하기] [나중에]
- 퇴근 확인·야근 독촉·기록 깜빡 알림은 카테고리 `COMMUTE_OUT` → **[퇴근 찍기]** [기록하기] [나중에]
- [출근 찍기]/[퇴근 찍기] 는 백그라운드 액션(`options: []`)이라 **앱을 열지 않고** 알림 시각으로 기록됩니다(이미 있으면 그대로 두고 안내만). 퇴근이면 남은 야근 독촉·기록 깜빡 알림을 즉시 취소하고 위젯도 새로 고칩니다.

## UIScene 라이프사이클 (1.0 빌드 10 · iOS 27 필수)

빌드 9 는 **앱이 열리지 않는 크래시**가 있었습니다. 코드 문제가 아니라 빌드 도구 문제였습니다.

- **원인**: 빌드 9 는 Codemagic 기본 Xcode 가 27.2 로 올라간 뒤 **iOS 27 SDK** 로 빌드됐는데, 애플은 *“iOS 27 부터 최신 SDK 로 빌드한 UIKit 앱은 UIScene 라이프사이클을 채택하지 않으면 실행되지 않는다”* 고 정했습니다. 옛 `AppDelegate` 방식(창을 스토리보드가 만드는 구조)이라 앱을 열자마자 `EXC_BREAKPOINT (SIGTRAP)` / `UIKitCore ___UIApplicationEvaluateRuntimeIssueForNoSceneLifecycleAdoption_block_invoke` 로 죽었습니다(App Store Connect 크래시 피드백으로 확인).
- **수정**: `Info.plist` 에 `UIApplicationSceneManifest`("Default Configuration", `$(PRODUCT_MODULE_NAME).SceneDelegate`)를 넣고 `UIMainStoryboardFile` 을 뺐습니다. `AppDelegate.swift` 에 `SceneDelegate`(창 + `CAPBridgeViewController`)와 `application(_:configurationForConnecting:options:)` 를 추가했고, 새 파일을 만들지 않아 Xcode 프로젝트 파일 수정은 없습니다.
- **백그라운드 실행 대비**: UIScene 에서는 지오펜스 이벤트로 앱이 백그라운드 실행될 때 씬(웹뷰)이 만들어지지 않습니다. 그래서 플러그인에 공개 진입점 `CommuteBootstrap.start()`(알림 델리게이트 + 위치 감시 복구 + 독촉·깜빡 예약)를 두고 `didFinishLaunchingWithOptions` 에서 부릅니다. `restoreMonitoring()` 은 이미 감시 중이면 다시 걸지 않도록 멱등으로 바꿨습니다.

## 퇴근 취소 (1.0 빌드 9)

근무 기록 탭의 **[기록 저장]** 옆에 `퇴근 취소` 버튼이 생겼습니다. 선택한 날짜에 퇴근 시간이 있을 때만 보입니다.

- **퇴근 시간(`actualEnd`)만** 지우고 출근 시간·정규 시간·메모·초과근무 재계산은 그대로 남깁니다(자동 퇴근이 잘못 찍혔을 때 사용).
- 빨간 **삭제**는 그날 기록을 통째로 지우는 버튼이라 따로 두고, 버튼 아래 문구로 차이를 알려 줍니다.
- 취소하면 위젯(App Group `widget_state`)과 네이티브 독촉·깜빡 상태에도 `clockOut` 이 빈 값으로 전달되어, 앱 로직대로 다시 "퇴근 전"으로 돌아갑니다(저녁에 다시 반경을 벗어나면 자동 퇴근이 다시 찍힐 수 있음).

## 점심시간대 자동 퇴근 제외 + 시작·종료 설정 (1.0 빌드 9 → 11)

설정 탭 → **자동 출퇴근 기록** 아래의 `점심시간대(11:30~13:30) 자동 퇴근 제외` 스위치(기본 **켜짐**)와 그 아래 **점심 제외 시작·종료** 입력칸.

- 빌드 11부터 시간대를 직접 정합니다(`www/index.html` 의 `lunchStart`·`lunchEnd`, 네이티브 `CommuteAutoRecordStore.Settings.lunchStart/lunchEnd`, 기본 `11:30`·`13:30`). 시간을 바꾸면 바로 `localStorage` 와 `UserDefaults` 에 저장되어, 앱이 꺼져 있어도 지오펜스가 같은 시간대로 판단합니다.
- **시작 < 종료**만 유효합니다. 비었거나 시작이 종료보다 늦으면 입력칸 아래에 안내가 뜨고, 저장하지 않고 이전 시간대를 그대로 씁니다. 스위치를 끄면 입력칸이 잠기고 예전(빌드 8)처럼 이탈 시각 그대로 자동 퇴근합니다.
- `CommuteLunchWindow.contains(date, settings:)` 가 (시작 이상 ~ 종료 미만)을 판단해, 옵션이 켜져 있으면 그 시간대 이탈은 **자동 퇴근 기록·대기 큐 적재·퇴근 기록할까요 알림**을 만들지 않습니다. 웹은 `isLunchTime()` 이 같은 기준을 씁니다.
- 오늘 야근 독촉을 끄거나 퇴근 깜빡 알림 3회를 예약하지도 않습니다(점심 외출이 저녁 알림을 꺼 버리지 않도록). 반경에 다시 들어오면 평소처럼 동작합니다. 출근 기록이 아직 없을 때의 자동 출근은 그대로 적용됩니다.
- 위젯에서 직접 누른 [퇴근 찍기]는 사용자의 명시적 기록이라 이 시간대에도 그대로 기록됩니다.

## 지금 야근 중인 사람 (1.0 빌드 12)

메인 화면 맨 위에 「지금 야근 중인 사람 N명」 카드가 있고, 숫자는 실제 서버 집계입니다(가짜 숫자 없음).

- Firebase Realtime Database `overtime-live` (`https://overtime-live-201df-default-rtdb.asia-southeast1.firebasedatabase.app`), 로그인 없음, 무료 Spark.
- 앱은 기록이 바뀔 때·앱을 열 때·20초마다 `live/{기기ID}` 에 `{working, date, ts}` 를 씁니다. `working` 은 "오늘 출근 기록이 있고 퇴근 기록은 아직 없음" 입니다.
- 카운터는 `working === true && date === 오늘` 인 기기 수를 셉니다. 어제 기록이나 퇴근한 기기는 빠집니다. 연결이 실패하면 숫자를 꾸며내지 않고 `—` 와 "연결 안 됨" 을 보여 줍니다.
- **🔥 야근 동지 응원하기**: `cheers/{오늘}/{기기ID}` 에 한 번만 씁니다(기기·날짜당 1회). 버튼 아래 숫자는 오늘 응원한 기기 수입니다.
- 보안 규칙: `live` 읽기 공개 · 기기별 쓰기, `cheers` 날짜별 읽기 · 기기별 쓰기, 형식(불리언/날짜 문자열/숫자) 검증에 실패하면 거부. 그 밖의 경로는 거부.
- iOS 에서는 `capacitor.config.json` 의 `CapacitorHttp.enabled` 로 fetch 가 네이티브로 나가 CORS·ATS 영향을 받지 않습니다(9초 제한).

## 오늘의 야근 영수증 · 치킨/커피 환산 (1.0 빌드 12)

- 설정 탭 → **야근 영수증 · 환산 기준**: 시급/월급(월 209시간으로 시급 환산), 야근 배율(1.0·1.5·2.0배, 기본 1.5), 치킨 한 마리(기본 20,000원), 아메리카노 한 잔(기본 4,500원), 메인 환산 끄기. 바꾸면 즉시 저장·반영됩니다.
- 메인 히어로 아래에 `오늘 96,375원어치 · 🍗 치킨 4.8마리 · ☕ 아메리카노 21.4잔` 이 실시간으로 보입니다. 퇴근 전이면 지금 시각까지 쌓인 초과근무로 계산합니다(저장은 하지 않음).
- **🧾 오늘 야근 영수증 뽑기**: 감열지 영수증(톱니 테두리·모노스페이스·바코드) 모달. 날짜·출근·퇴근·정규 퇴근·초과근무·시간당 단가·오늘의 환산·치킨/커피·위트 한 줄(20개 중 날짜·분 기준 고정)이 들어갑니다.
- **이미지로 저장 · 공유**: 1080px Canvas PNG 를 만듭니다. iOS 는 `@capacitor/filesystem`(CACHE) + `@capacitor/share` 공유 시트, 웹은 `navigator.share({files})` → 안 되면 다운로드.

## 히어로 환산 배지 레이아웃 (1.0 빌드 13)

- 빌드 12 실기기 화면에서 0분 상태의 배지(`🌙 오늘 야근 0분 — 아직은 치킨 0.0마리`)가 한 줄 고정(`white-space:nowrap`)이라 히어로 왼쪽 열(폭 159~167px)을 넘어 오른쪽 카피바라 이미지 뒤로 잘려 들어갔습니다.
- 고침: 배지 알약을 `white-space:normal`·`overflow-wrap:anywhere`·`max-width:100%` 로 줄바꿈 허용, `.convert` 와 히어로 왼쪽 열·`.split` 에 `min-width:0`(그리드 자식이 내용 폭 아래로 줄어들 수 있게), 0분 문구는 두 알약 `🌙 오늘 야근 0분` · `🍗 아직은 치킨 0마리` 로 분리했습니다.
- 확인: `tests/verify-13.py` 가 375×667·390×844 두 뷰포트 × (기록 없음·0분·진행 중 0분·진행 중 초과근무·퇴근 완료) 다섯 상태에서 히어로 왼쪽 열의 모든 요소가 카피바라 이미지 왼쪽 경계를 넘지 않고(`겹침 0`), 가로로 잘리거나 카드가 넘치지 않는지(`scrollWidth`)를 재고 스크린샷을 남깁니다.

## 검증

```bash
python3 tests/verify-13.py               # 히어로 배지 잘림/겹침 레이아웃 (375·390 두 폭 × 다섯 상태, 헤드리스)
python3 tests/verify-12.py               # 라이브 카운터·치킨/커피 환산·영수증 PNG (헤드리스)
python3 tests/verify-native-config.py    # 정적 구성 검사 (UIScene manifest·SceneDelegate 포함)
python3 tests/verify-cancel-lunch.py     # 퇴근 취소 버튼 + 점심시간대 자동 퇴근 제외 (헤드리스)
python3 tests/verify-lunch-setting.py    # 점심 제외 시작·종료 설정·검증·네이티브 동기화 (헤드리스)
python3 tests/verify-widget.py           # 위젯 저장소 규칙·App Group·알림 액션·웹 동기화 (헤드리스)
python3 tests/verify-autorecord.py   # 자동 출퇴근 기록 규칙·대기 큐·웹 연동 (헤드리스)
python3 tests/verify-native-config.py    # 정적 구성 검사
python3 tests/verify-nag.py              # 문구 200개·예약/취소 규칙·웹 연동 (헤드리스)
python3 tests/verify-forget.py           # 문구 150개·이탈 후 3회 예약/취소·웹 연동 (헤드리스)
python3 tests/verify-ios-web.py          # 기존 기능 회귀 (헤드리스)
python3 tests/verify-bridge-mock.py      # 가짜 네이티브 브리지 (헤드리스)
```

## 기존 기록 가져오기

설정 탭 → **기존 기록 가져오기**에서
- 브라우저 웹앱의 `CSV 저장` 파일
- 이 앱의 `JSON 백업` 파일
- 엑셀에서 복사한 표(붙여넣기)

를 불러올 수 있습니다. 기존 날짜는 기본적으로 유지하고, 체크박스를 켜야 덮어씁니다.
