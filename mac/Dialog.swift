import SwiftUI
import AppKit

struct Dialog: View {
    @EnvironmentObject var m: Model
    let id: SheetID
    @State private var diff = ""
    @State private var allFiles = false
    @State private var filter = ""
    var body: some View {
        VStack(alignment:.leading,spacing:18) {
            switch id {
            case .preview:
                let total = ByteCountFormatter.string(fromByteCount:Int64(m.preview["bytes"].n),countStyle:.file)
                Title("确认收录范围",m.previewRoot)
                Text("\(m.preview["count"].n) 个普通文件，共 \(total)").font(.headline)
                if let skips = m.preview["skipped"].raw as? [String:Int], !skips.isEmpty {
                    Text("已排除　" + skips.keys.sorted().map { "\($0) \(skips[$0] ?? 0)" }.joined(separator:"   ")).foregroundStyle(amber)
                }
                Text("当前清单前 50 项").foregroundStyle(muted)
                ScrollView {
                    Text(m.preview["names"].list.map(\.str).joined(separator:"\n"))
                        .font(.system(.body,design:.monospaced)).frame(maxWidth:.infinity,alignment:.leading).textSelection(.enabled)
                }.padding().background(paper,in:RoundedRectangle(cornerRadius:10)).frame(height:156)
                Text("将保存所选目录内的文件，包括未提交的修改。自动跳过链接、部分密钥与构建目录、超过 64 MiB 的文件。过滤无法识别所有敏感资料，请先检查目录。默认关闭持续收录，不修改原文件。").foregroundStyle(muted).lineSpacing(5)
                controls { Button("建立本地档案") { m.confirmProject() }.buttonStyle(ActionStyle(strong:true)) }
            case .compose:
                let name = ["goal":"当前目标","next":"下一步","question":"待核实","note":"工作记录","decision":"项目决定","revoke":"撤销原因"][m.editorKind] ?? "记录"
                Title(m.previous.isEmpty ? name : (m.editorKind == "revoke" ? "撤销项目决定" : "更正项目决定"),"保留此前的历史和依据。发布交接时可以预览内容。")
                if !m.evidence.isEmpty { Tag("已关联原始证据") }
                if !m.previous.isEmpty && m.status["published"].exists {
                    Text("为避免旧决定继续传播，保存时先撤回现有交接。").foregroundStyle(amber)
                } else if m.status["published"]["auto"].flag {
                    Text("本项目已开启自动发布，保存的内容会同步到项目交接页。").foregroundStyle(amber)
                }
                TextEditor(text:$m.draft).font(.system(size:15)).lineSpacing(4).padding(10).frame(height:170)
                    .overlay(RoundedRectangle(cornerRadius:10).stroke(edge))
                controls {
                    Button(m.editorKind == "revoke" ? "确认撤销" : "保存" + name) { m.submit() }.buttonStyle(ActionStyle(strong:true))
                        .disabled(m.draft.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty)
                }
            case .inspect:
                Title(m.detail["title"].str, m.detail["time"].displayDate + "   ·   #" + String(m.detail["seq"].n))
                Text(m.detail["address"].str).font(.system(.caption,design:.monospaced)).foregroundStyle(muted).textSelection(.enabled)
                ScrollView {
                    Text(m.detail["text"].str).lineSpacing(5).textSelection(.enabled).frame(maxWidth:.infinity,alignment:.leading)
                }.padding(16).background(paper,in:RoundedRectangle(cornerRadius:12)).frame(height:270)
                if m.detail["truncated"].flag { Text("仅展示前 20 万字，完整原文可从备份取回。").foregroundStyle(amber) }
                if !m.detail["refs"].list.isEmpty {
                    ScrollView(.horizontal) {
                        HStack {
                            ForEach(m.detail["refs"].list.map(\.str),id:\.self) { ref in
                                Button("依据 ↗ " + String(ref.prefix(6))) { m.inspect(ref) }.buttonStyle(ActionStyle())
                            }
                        }
                    }
                }
                controls(close:true) {
                    if m.detail["kind"].str == "artifact/1" {
                        Button("恢复成果到新目录…") { m.restore() }.buttonStyle(ActionStyle())
                    }
                    if !m.offline {
                        Button("关联笔记") { m.compose("note",evidence:m.detail.id) }.buttonStyle(ActionStyle())
                        Button("据此确认决定") { m.compose("decision",evidence:m.detail.id) }.buttonStyle(ActionStyle(strong:true))
                    }
                }
            case .version:
                Title(m.detail["title"].str,"#\(m.detail["seq"].n)　\(m.detail["time"].displayDate)　·　可预览 2 MiB 内的文本")
                if diff.isEmpty {
                    HStack {
                        Picker("内容", selection:$allFiles) {
                            Text("与上版比较").tag(false)
                            Text("全部文件").tag(true)
                        }.labelsHidden().pickerStyle(.segmented).frame(width:210)
                        TextField("筛选文件路径", text:$filter).textFieldStyle(.roundedBorder)
                    }
                }
                ScrollView {
                    if diff.isEmpty {
                        LazyVStack(alignment:.leading,spacing:11) {
                            let listing = allFiles ? m.differences["files"].list.map { Item(["path":$0.str, "action":"查看"]) } : m.differences["changes"].list
                            let filtered = listing.filter { filter.isEmpty || $0["path"].str.localizedCaseInsensitiveContains(filter) }
                            if filtered.isEmpty { Text(filter.isEmpty && !allFiles ? "文件内容与上一版本一致" : "没有匹配的文件") }
                            ForEach(Array(filtered.enumerated()),id:\.offset) { _,r in
                                Button {
                                    m.perform {
                                        let data = try await m.call(allFiles ? "read" : "diff",["id":m.detail.id,"file":r["path"].str])
                                        diff = data["text"].str.isEmpty ? (allFiles ? "空文件" : "无文本差异") : data["text"].str
                                    }
                                } label: {
                                    HStack {
                                        Tag(r["action"].str,r["action"].str == "移除" ? amber : green)
                                        Text(r["path"].str).lineLimit(1).truncationMode(.middle)
                                        Spacer()
                                        Image(systemName:"chevron.right").foregroundStyle(muted)
                                    }.contentShape(Rectangle())
                                }.buttonStyle(.plain)
                            }
                        }
                    } else {
                        Text(diff).font(.system(.body,design:.monospaced)).frame(maxWidth:.infinity,alignment:.leading).textSelection(.enabled)
                    }
                }.padding(14).background(paper,in:RoundedRectangle(cornerRadius:10)).frame(height:300).id(diff.isEmpty)
                controls(close:true) {
                    if !diff.isEmpty { Button("返回清单") { diff = "" }.buttonStyle(ActionStyle()) }
                    Button("恢复到新目录…") { m.restore() }.buttonStyle(ActionStyle(strong:true))
                }
            case .importFile:
                Title("选择要接入的资料","只读取你指定的文件。")
                Text("支持 Codex 日志、Claude Code 会话、OpenCode 会话导出，以及 Markdown 和纯文本。请确认文件仅含本项目允许保留的内容。日志可能含有工具输出和敏感信息。")
                    .lineSpacing(6)
                Toggle("随项目同步此文件的新内容",isOn:$m.follow)
                Text("持续记录需要在项目中开启收录，也可点击「立即同步」。").foregroundStyle(muted)
                controls {
                    Button("选择文件…") {
                        if let file = m.panel("导入所选文件",file:true) {
                            m.performOp("import",["path":file.path,"follow":m.follow])
                        }
                    }.buttonStyle(ActionStyle(strong:true))
                }
            case .publish:
                Title("向项目发布交接页","写入 .handoff/NOW.md")
                Text("项目中的其他程序、协作者和云端助手可能读到这份交接。请确认预览内容与目录的版本控制范围。更新不会覆盖手工修改的页面。").lineSpacing(6)
                Toggle("为助手新建缺少的项目导航文件",isOn:$m.allowGuides)
                Text("仅在文件不存在时创建 AGENTS.md 和 CLAUDE.md，内容为指向交接页的固定说明。不会修改现有说明。").foregroundStyle(muted).lineSpacing(4)
                if m.includeExcerpts {
                    Text("本次包含会话摘录，发布后不会自动更新。").foregroundStyle(amber)
                } else {
                    Toggle("后续手写内容和文件版本状态自动更新到交接页", isOn:$m.autoPublish)
                    Text("开启后，新增目标、笔记、决定和待核实事项将进入项目目录。不会自动发布导入的对话。").foregroundStyle(muted).lineSpacing(4)
                }
                controls {
                    Button("确认发布") {
                        m.performOp("publish",["fingerprint":m.status[m.includeExcerpts ? "excerptsHash" : "fingerprint"].str,
                                               "guides":m.allowGuides,"auto":m.autoPublish,"excerpts":m.includeExcerpts],message:"交接页已发布")
                    }.buttonStyle(ActionStyle(strong:true))
                }
            }
        }.padding(28).frame(width:580).foregroundStyle(ink).background(.white).disabled(m.busy)
    }

    private func controls<Content:View>(close: Bool = false,@ViewBuilder content: () -> Content) -> some View {
        HStack {
            if m.busy { ProgressView().controlSize(.small) }
            Spacer()
            Button(close ? "关闭" : "取消") { m.sheet = nil }.keyboardShortcut(.cancelAction).buttonStyle(ActionStyle())
            content()
        }
    }
}
