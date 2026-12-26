import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct Item: Identifiable {
    let raw: Any
    init(_ raw: Any = NSNull()) { self.raw = raw }
    subscript(_ key: String) -> Item { Item((raw as? [String:Any])?[key] ?? NSNull()) }
    var str: String { raw as? String ?? "" }
    var flag: Bool { raw as? Bool ?? false }
    var n: Int { raw as? Int ?? 0 }
    var exists: Bool { !(raw is NSNull) }
    var list: [Item] { (raw as? [Any] ?? []).map(Item.init) }
    var id: String { self["id"].str }
    var displayDate: String {
        guard !str.isEmpty else { return "尚无记录" }
        let parser = ISO8601DateFormatter()
        parser.formatOptions.insert(.withFractionalSeconds)
        guard let date = parser.date(from: str) ?? ISO8601DateFormatter().date(from: str) else { return str }
        let f = DateFormatter()
        f.dateFormat = "MM/dd  HH:mm"
        return f.string(from: date)
    }
}

struct ArchiveError: LocalizedError {
    var message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

enum Bridge {
    static func send(_ payload: [String:Any]) async throws -> Item {
        let request = try JSONSerialization.data(withJSONObject: payload)
        return try await Task.detached(priority: .userInitiated) {
            let bin = Process()
            let paths = ["/opt/homebrew/opt/python@3.12/bin/python3.12", "/opt/homebrew/bin/python3", "/usr/bin/python3"]
            guard let exe = paths.first(where: { FileManager.default.isExecutableFile(atPath: $0) }),
                  let service = Bundle.main.url(forResource: "relayctl", withExtension: nil) else {
                throw ArchiveError("没有找到本地读取程序，请检查 Python 3 和应用资源。")
            }
            bin.executableURL = URL(fileURLWithPath: exe)
            bin.arguments = ["-I", "-B", service.path, "rpc"]
            bin.currentDirectoryURL = service.deletingLastPathComponent()
            let input = Pipe(), output = Pipe()
            bin.standardInput = input
            bin.standardOutput = output
            bin.standardError = output
            try bin.run()
            try input.fileHandleForWriting.write(contentsOf: request)
            try input.fileHandleForWriting.close()
            let data = output.fileHandleForReading.readDataToEndOfFile()
            bin.waitUntilExit()
            guard let result = try? JSONSerialization.jsonObject(with: data) as? [String:Any] else {
                throw ArchiveError("本地服务无法启动。请确认已安装 Python 3.9 或以上及 SQLite FTS5。\n" + String(decoding: data.prefix(400), as: UTF8.self))
            }
            if let message = result["error"] as? String { throw ArchiveError(message) }
            return Item(result["result"] ?? NSNull())
        }.value
    }
}

enum SectionID: String, CaseIterable {
    case overview = "工作概览", timeline = "时间线", segments = "对话脉络", versions = "文件版本", decisions = "决定与纠正", handoff = "交接页", sources = "来源与备份"
    var symbol: String {
        switch self {
        case .overview: return "square.grid.2x2"
        case .timeline: return "clock.arrow.circlepath"
        case .segments: return "bubble.left.and.bubble.right"
        case .versions: return "square.stack.3d.up"
        case .decisions: return "checkmark.seal"
        case .handoff: return "doc.text"
        case .sources: return "externaldrive"
        }
    }
}

enum SheetID: String, Identifiable {
    case compose, inspect, importFile, publish, version, preview
    var id: String { rawValue }
}

@MainActor
final class Model: ObservableObject {
    @Published var spaces = [Item]()
    @Published var selected = ""
    @Published var status = Item()
    @Published var section = SectionID.overview
    @Published var busy = false
    @Published var error: String?
    @Published var toast = ""
    @Published var rows: [Item] = []
    @Published var query = ""
    @Published var sheet: SheetID?
    @Published var editorKind = "note"
    @Published var draft = ""
    @Published var previous = ""
    @Published var evidence = ""
    @Published var detail = Item()
    @Published var differences = Item()
    @Published var preview = Item()
    @Published var previewRoot = ""
    @Published var allowGuides = false
    @Published var autoPublish = false
    @Published var includeExcerpts = false
    @Published var follow = false
    @Published var more = false
    @Published var modelDraft = ""
    @Published var generating = false
    private var timer: Timer?
    private var runningTick = false

    init() {
        perform { try await self.reload() }
        timer = Timer.scheduledTimer(withTimeInterval: 15, repeats: true) { [weak self] _ in
            Task { @MainActor in await self?.tick() }
        }
    }

    var offline: Bool { status["offline"].flag }
    var paused: Bool { status["paused"].flag }
    var label: String { offline ? "离线档案" : (paused ? "手动收录" : "持续收录中") }
    func perform(_ action: @escaping @MainActor () async throws -> Void) {
        guard !busy else { return }
        busy = true
        Task {
            defer { busy = false }
            do { try await action() }
            catch { self.error = error.localizedDescription }
        }
    }

    func notify(_ message: String) {
        toast = message
        Task {
            try? await Task.sleep(nanoseconds: 4_000_000_000)
            if toast == message { toast = "" }
        }
    }

    func call(_ op: String, _ extra: [String:Any] = [:]) async throws -> Item {
        var request = extra
        request["op"] = op
        if !selected.isEmpty { request["space"] = selected }
        return try await Bridge.send(request)
    }

    func reload(_ choose: String? = nil) async throws {
        let all = try await call("list").list
        let sid = choose ?? (all.contains { $0.id == selected } ? selected : all.first?.id ?? "")
        spaces = all
        if sid != selected {
            status = Item()
            selected = sid
            rows = []
            query = ""
            section = .overview
            modelDraft = ""
            includeExcerpts = false
        }
        guard !selected.isEmpty else { return }
        status = try await call("status")
        if section == .versions || section == .timeline { try await loadRows() }
        if section == .segments { rows = status["segments"].list }
    }

    func tick() async {
        guard !busy, !runningTick, spaces.contains(where: { !$0["paused"].flag }) else { return }
        runningTick = true
        defer { runningTick = false }
        do {
            _ = try await call("tick")
            if !busy && sheet == nil && !selected.isEmpty {
                let sid = selected
                let latest = try await call("status")
                if !busy && selected == sid && sheet == nil {
                    if status["count"].n != latest["count"].n {
                        if section == .segments { rows = latest["segments"].list }
                        if (section == .versions || section == .timeline) && query.isEmpty && rows.count <= 50 {
                            perform { try await self.loadRows() }
                        }
                    }
                    status = latest
                }
            }
        } catch { notify("后台收录未完成，请检查来源。") }
    }

    func loadRows(append: Bool = false) async throws {
        var args: [String:Any] = ["query": query, "limit": 50]
        if append, let last = rows.last { args["before"] = last["seq"].n }
        let result = try await call(section == .versions ? "versions" : "timeline", args)
        rows = (append ? rows : []) + result.list
        more = result.list.count == 50
    }

    func navigate(_ next: SectionID) {
        guard !busy else { return }
        section = next
        query = ""
        rows = []
        if next == .versions || next == .timeline { perform { try await self.loadRows() } }
        if next == .segments { rows = status["segments"].list }
    }

    func performOp(_ op: String, _ args: [String:Any] = [:], message: String = "") {
        perform {
            let res = try await self.call(op, args)
            self.sheet = nil
            try await self.reload()
            if !res["remaining"].list.isEmpty {
                self.error = "已停止发布。以下文件有手工改动，已保留，请自行核对。\n" + res["remaining"].list.map(\.str).joined(separator:"\n")
            } else if op == "publish", !res["skipped"].list.isEmpty {
                self.notify("已发布。保留了已有的项目说明文件。")
            } else if op == "import" || op == "connect" {
                self.notify("已新增 \(res["added"].n) 条记录")
            } else if op == "scan" && !res["changed"].flag {
                self.notify("已核对，文件没有变化")
            } else if !message.isEmpty { self.notify(message) }
        }
    }

    func compose(_ kind: String = "note", item: Item? = nil, evidence: String = "") {
        editorKind = kind
        previous = item?.id ?? ""
        self.evidence = evidence
        draft = kind == "revoke" ? "" : (item?["text"].str ?? status["goals"][kind].str)
        sheet = .compose
    }

    func submit() {
        var args: [String:Any] = ["kind":editorKind, "text":draft]
        if !previous.isEmpty { args["previous"] = previous }
        if !evidence.isEmpty { args["evidence"] = evidence }
        performOp("write", args, message:"已保存到本地档案")
    }

    func inspect(_ identity: String) {
        perform {
            let res = try await self.call("show", ["id":identity])
            if res["kind"].str == "tree/1" {
                self.differences = try await self.call("diff", ["id":identity])
                self.sheet = .version
            } else { self.sheet = .inspect }
            self.detail = res
        }
    }

    func panel(_ title: String, file: Bool = false) -> URL? {
        let p = NSOpenPanel()
        p.canChooseFiles = file
        p.canChooseDirectories = !file
        p.canCreateDirectories = !file
        p.prompt = title
        p.title = title
        p.showsHiddenFiles = file
        if file { p.allowedContentTypes = ["jsonl","ndjson","json","md","txt"].compactMap { UTType(filenameExtension:$0) } }
        return p.runModal() == .OK ? p.url : nil
    }

    func ask(_ title: String, _ message: String, _ action: String) -> Bool {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = message
        alert.addButton(withTitle: action)
        alert.addButton(withTitle: "取消")
        return alert.runModal() == .alertFirstButtonReturn
    }

    func newSpace() {
        guard let url = panel("选择项目文件夹") else { return }
        perform {
            self.previewRoot = url.path
            self.preview = try await self.call("preview", ["path":url.path])
            self.sheet = .preview
        }
    }

    func confirmProject() {
        perform {
            let r = try await self.call("new", ["path":self.previewRoot])
            self.sheet = nil
            try await self.reload(r.id)
            self.notify("第一份文件版本已保存")
        }
    }

    func restore() {
        guard let parent = panel("选择恢复位置") else { return }
        let dest = parent.appendingPathComponent("Xuming-Restored-\(detail["seq"].n)-\(UUID().uuidString.prefix(6))")
        perform {
            _ = try await self.call("restore", ["id":self.detail.id, "path":dest.path])
            self.sheet = nil
            self.notify("已恢复到新目录")
            NSWorkspace.shared.activateFileViewerSelecting([dest])
        }
    }

    func recover() {
        guard let url = panel("打开完整备份目录") else { return }
        perform {
            let r = try await self.call("verify", ["path":url.path])
            guard self.ask("已校验 \(r["events"].n) 条记录",
                           "请确认这是你信任且没有遗漏清除操作的私有备份。导入后保持离线，不会恢复旧授权。\n\n清单 SHA-256\n" + r["checksum"].str, "导入档案") else { return }
            let res = try await self.call("recover", ["path":url.path, "trusted":true, "checksum":r["checksum"].str])
            try await self.reload(res.id)
        }
    }

    func startBackup(_ scheduled: Bool = false) {
        guard let url = panel("选择私有备份位置") else { return }
        guard ask(scheduled ? "开启定时备份" : "生成完整备份", "目标会收到本项目所有已收录文件和会话。请选择受保护的位置。备份包含明文，请勿公开。\n\n" + url.path + (scheduled ? "\n\n有新记录且启用持续收录时，每 12 小时生成一份。历史备份由你管理。" : ""), "备份") else { return }
        performOp(scheduled ? "schedule" : "backup", ["path":url.path], message:"完整备份已写入并校验")
    }
}
