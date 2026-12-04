import Foundation

// MARK: - 자동 출퇴근 기록 (사용자가 설정에서 켤 때만 동작)

/// 반경 진입/이탈 때 출근·퇴근 기록을 자동으로 남기는 옵션의 저장소.
///
/// - 설정(자동 출근/자동 퇴근)은 둘 다 기본 **꺼짐**이고, 앱이 백그라운드·완전 종료
///   상태여도 읽을 수 있도록 `UserDefaults` 에 보관한다.
/// - 앱이 꺼져 있는 동안 지오펜스가 만든 기록은 **대기 큐**에 넣어 두고, 앱이 다시
///   열리면 웹 레이어가 가져가 `localStorage` 기록에 반영한 뒤 큐에서 지운다.
/// - 오늘 이미 기록된 시각은 절대 덮어쓰지 않는다(같은 날 같은 종류는 한 번만).
enum CommuteAutoRecordStore {
    private static let defaults = UserDefaults.standard
    private static let settingsKey = "autoRecord.settings.v1"
    private static let dayKey = "autoRecord.day.v1"
    private static let pendingKey = "autoRecord.pending.v1"

    struct Settings: Codable {
        var autoClockIn: Bool
        var autoClockOut: Bool
        /// 점심 제외 시간대에는 반경을 벗어나도 자동 퇴근을 기록하지 않는다(기본 켜짐).
        var skipLunchExit: Bool
        /// 점심 제외 시작·종료 시각("HH:MM"). 사용자가 설정 탭에서 바꿀 수 있다(기본 11:30·13:30).
        var lunchStart: String
        var lunchEnd: String

        static let off = Settings(autoClockIn: false,
                                 autoClockOut: false,
                                 skipLunchExit: true,
                                 lunchStart: CommuteLunchWindow.defaultStartText,
                                 lunchEnd: CommuteLunchWindow.defaultEndText)

        init(autoClockIn: Bool,
             autoClockOut: Bool,
             skipLunchExit: Bool = true,
             lunchStart: String = CommuteLunchWindow.defaultStartText,
             lunchEnd: String = CommuteLunchWindow.defaultEndText) {
            self.autoClockIn = autoClockIn
            self.autoClockOut = autoClockOut
            self.skipLunchExit = skipLunchExit
            let window = CommuteLunchWindow.normalized(start: lunchStart, end: lunchEnd)
            self.lunchStart = window.startText
            self.lunchEnd = window.endText
        }

        // 이전 빌드에 저장된 설정에는 새 키가 없으므로,
        // 디코딩이 실패해 설정이 통째로 꺼지지 않도록 기본값을 채운다.
        enum CodingKeys: String, CodingKey { case autoClockIn, autoClockOut, skipLunchExit, lunchStart, lunchEnd }

        init(from decoder: Decoder) throws {
            let container = try decoder.container(keyedBy: CodingKeys.self)
            autoClockIn = try container.decodeIfPresent(Bool.self, forKey: .autoClockIn) ?? false
            autoClockOut = try container.decodeIfPresent(Bool.self, forKey: .autoClockOut) ?? false
            skipLunchExit = try container.decodeIfPresent(Bool.self, forKey: .skipLunchExit) ?? true
            let window = CommuteLunchWindow.normalized(
                start: try container.decodeIfPresent(String.self, forKey: .lunchStart) ?? CommuteLunchWindow.defaultStartText,
                end: try container.decodeIfPresent(String.self, forKey: .lunchEnd) ?? CommuteLunchWindow.defaultEndText)
            lunchStart = window.startText
            lunchEnd = window.endText
        }
    }

    /// 오늘의 기록 상태(웹에서 저장된 값 + 자동 기록). 덮어쓰기 판단에 쓴다.
    struct Day: Codable {
        var date: String
        var clockIn: String
        var clockOut: String
    }

    /// 앱이 꺼져 있는 동안 지오펜스가 만든 기록 한 건.
    struct Pending: Codable {
        var id: String
        var date: String
        var type: String
        var time: String
        var epoch: Double
        var createdAt: Double
    }

    // MARK: 설정

    static var settings: Settings {
        get {
            guard let data = defaults.data(forKey: settingsKey),
                  let value = try? JSONDecoder().decode(Settings.self, from: data) else {
                return .off
            }
            return value
        }
        set {
            if let data = try? JSONEncoder().encode(newValue) {
                defaults.set(data, forKey: settingsKey)
            }
        }
    }

    // MARK: 오늘 상태 / 대기 큐

    static var day: Day? {
        get {
            guard let data = defaults.data(forKey: dayKey) else { return nil }
            return try? JSONDecoder().decode(Day.self, from: data)
        }
        set {
            guard let value = newValue, let data = try? JSONEncoder().encode(value) else {
                defaults.removeObject(forKey: dayKey)
                return
            }
            defaults.set(data, forKey: dayKey)
        }
    }

    static var pending: [Pending] {
        get {
            guard let data = defaults.data(forKey: pendingKey) else { return [] }
            return (try? JSONDecoder().decode([Pending].self, from: data)) ?? []
        }
        set {
            if newValue.isEmpty {
                defaults.removeObject(forKey: pendingKey)
            } else if let data = try? JSONEncoder().encode(newValue) {
                defaults.set(data, forKey: pendingKey)
            }
        }
    }

    static func dayState(for date: String) -> Day {
        if let day = day, day.date == date { return day }
        return Day(date: date, clockIn: "", clockOut: "")
    }

    /// 웹이 보낸 오늘 기록을 반영한다. 아직 웹에 반영되지 않은 자동 기록(대기 큐)은 지우지 않는다.
    static func merge(webClockIn: String, webClockOut: String, date: String) {
        var current = dayState(for: date)
        let waitingIn = pending.contains { $0.date == date && $0.type == "in" }
        let waitingOut = pending.contains { $0.date == date && $0.type == "out" }
        if !webClockIn.isEmpty {
            current.clockIn = webClockIn
        } else if !waitingIn {
            current.clockIn = ""
        }
        if !webClockOut.isEmpty {
            current.clockOut = webClockOut
        } else if !waitingOut {
            current.clockOut = ""
        }
        day = current
    }

    /// 자동 기록 한 건을 만든다. 이미 기록이 있으면 nil 을 돌려주고 아무것도 바꾸지 않는다.
    /// - `type` 은 "in" / "out".
    static func record(date: String, type: String, time: String, at now: Date) -> Pending? {
        var current = dayState(for: date)
        if type == "in" {
            guard current.clockIn.isEmpty else { return nil }
            current.clockIn = time
        } else {
            // 퇴근은 출근 기록이 있을 때만, 그리고 아직 퇴근 기록이 없을 때만 남긴다.
            guard !current.clockIn.isEmpty, current.clockOut.isEmpty else { return nil }
            current.clockOut = time
        }
        day = current
        var list = pending.filter { !($0.date == date && $0.type == type) }
        let entry = Pending(id: "\(date)-\(type)-\(Int(now.timeIntervalSince1970))",
                            date: date,
                            type: type,
                            time: time,
                            epoch: now.timeIntervalSince1970 * 1000.0,
                            createdAt: now.timeIntervalSince1970)
        list.append(entry)
        pending = list
        return entry
    }

    /// 웹이 기록에 반영(또는 이미 같은 기록이 있음을 확인)한 뒤 큐에서 지운다.
    static func acknowledge(ids: [String]) {
        guard !ids.isEmpty else { return }
        pending = pending.filter { !ids.contains($0.id) }
    }

    // MARK: 웹/화면에 보여 줄 값

    static func payload(_ entry: Pending) -> [String: Any] {
        [
            "id": entry.id,
            "date": entry.date,
            "type": entry.type,
            "time": entry.time,
            "epoch": entry.epoch
        ]
    }

    static func settingsPayload() -> [String: Any] {
        let value = settings
        return ["autoClockIn": value.autoClockIn,
                "autoClockOut": value.autoClockOut,
                "skipLunchExit": value.skipLunchExit,
                "lunchStart": value.lunchStart,
                "lunchEnd": value.lunchEnd]
    }

    static func status(now: Date = Date()) -> [String: Any] {
        let today = CommuteNagPlanner.dayKey(now)
        let current = dayState(for: today)
        return [
            "settings": settingsPayload(),
            "date": today,
            "clockIn": current.clockIn,
            "clockOut": current.clockOut,
            "pending": pending.map { payload($0) }
        ]
    }
}

// MARK: - 점심 제외 시간대 (설정에서 바꾼 값, 기본 11:30~13:30)

/// 점심 먹으려고 회사 반경을 잠깐 벗어나는 시간대.
/// 이 시간대의 지오펜스 이탈은 '퇴근'이 아니므로 자동 퇴근·대기 큐·퇴근 알림을 만들지 않는다.
/// 시작·종료 시각은 설정 탭에서 정한 `lunchStart`·`lunchEnd` 를 쓰고(기본 11:30 ~ 13:30),
/// 설정에서 끄면 예전처럼 이탈 시각 그대로 동작한다.
enum CommuteLunchWindow {
    static let defaultStartText = "11:30"
    static let defaultEndText = "13:30"
    static let defaultStartMinutes = 11 * 60 + 30
    static let defaultEndMinutes = 13 * 60 + 30

    /// "HH:MM" → 자정부터의 분. 형식이 틀리면 nil.
    static func minutes(from text: String) -> Int? {
        let parts = text.split(separator: ":", omittingEmptySubsequences: false)
        guard parts.count == 2,
              let hour = Int(parts[0]), let minute = Int(parts[1]),
              (0...23).contains(hour), (0...59).contains(minute) else { return nil }
        return hour * 60 + minute
    }

    static func text(_ minutes: Int) -> String {
        String(format: "%02d:%02d", minutes / 60, minutes % 60)
    }

    /// 시작 < 종료인 유효한 시간대만 돌려준다. 잘못된 값이면 기본 11:30~13:30.
    static func normalized(start: String, end: String)
        -> (startText: String, endText: String, startMinutes: Int, endMinutes: Int) {
        guard let startMinutes = minutes(from: start),
              let endMinutes = minutes(from: end),
              startMinutes < endMinutes else {
            return (defaultStartText, defaultEndText, defaultStartMinutes, defaultEndMinutes)
        }
        return (text(startMinutes), text(endMinutes), startMinutes, endMinutes)
    }

    /// `settings` 에 저장된 시작·종료 시각으로 판단한다(기본 인자는 UserDefaults 의 현재 설정).
    static func contains(_ date: Date,
                         settings: CommuteAutoRecordStore.Settings = CommuteAutoRecordStore.settings,
                         calendar: Calendar = .current) -> Bool {
        let window = normalized(start: settings.lunchStart, end: settings.lunchEnd)
        let parts = calendar.dateComponents([.hour, .minute], from: date)
        guard let hour = parts.hour, let minute = parts.minute else { return false }
        let minutes = hour * 60 + minute
        return minutes >= window.startMinutes && minutes < window.endMinutes
    }
}
