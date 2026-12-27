import AppKit
import SwiftUI

let paper = Color(red:0.974, green:0.972, blue:0.957)
let rail = Color(red:0.925, green:0.94, blue:0.919)
let ink = Color(red:0.11, green:0.18, blue:0.155)
let muted = Color(red:0.36, green:0.42, blue:0.39)
let green = Color(red:0.075, green:0.35, blue:0.27)
let mint = Color(red:0.86, green:0.915, blue:0.86)
let amber = Color(red:0.69, green:0.37, blue:0.15)
let edge = Color.black.opacity(0.08)

struct ActionStyle: ButtonStyle {
    var strong = false
    var destructive = false
    @Environment(\.isEnabled) var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.system(size:13,weight:.medium))
            .padding(.horizontal,15).frame(height:34)
            .foregroundStyle(strong ? .white : destructive ? Color.red : ink)
            .background(strong ? green : Color.white, in:RoundedRectangle(cornerRadius:9))
            .overlay(RoundedRectangle(cornerRadius:9).stroke(edge))
            .opacity(!enabled ? 0.4 : configuration.isPressed ? 0.65 : 1)
    }
}

struct Panel<Content:View>: View {
    var spacing: CGFloat = 14
    @ViewBuilder var content: () -> Content
    var body: some View {
        VStack(alignment:.leading,spacing:spacing,content:content)
            .padding(20).frame(maxWidth:.infinity,alignment:.leading)
            .background(Color.white, in:RoundedRectangle(cornerRadius:15))
            .overlay(RoundedRectangle(cornerRadius:15).stroke(edge))
    }
}

struct Tag: View {
    let title: String
    var color = green
    init(_ title: String, _ color: Color = green) { self.title = title; self.color = color }
    var body: some View {
        Text(title).font(.system(size:11,weight:.medium)).foregroundStyle(color)
            .padding(.horizontal,9).padding(.vertical,4)
            .background(color.opacity(0.09), in: Capsule())
    }
}

struct Title: View {
    var text: String
    var sub: String
    init(_ text:String, _ sub:String) { self.text = text; self.sub = sub }
    var body: some View {
        VStack(alignment:.leading,spacing:7) {
            Text(text).font(.system(size:25,weight:.bold)).foregroundStyle(ink)
            Text(sub).font(.system(size:13)).foregroundStyle(muted).lineLimit(2).truncationMode(.middle)
        }
    }
}

struct Empty: View {
    let icon: String
    let text: String
    var body: some View {
        VStack(spacing:14) {
            Image(systemName:icon).font(.system(size:26,weight:.light)).foregroundStyle(green)
            Text(text).foregroundStyle(muted).multilineTextAlignment(.center).lineSpacing(5)
        }.padding(32).frame(maxWidth:.infinity)
    }
}

struct Mark: View {
    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius:11).fill(green)
            Image(systemName:"square.3.layers.3d").font(.system(size:23,weight:.medium)).foregroundStyle(.white)
        }.frame(width:40,height:40)
    }
}

struct Cover: View {
    var body: some View {
        ZStack {
            Circle().fill(mint.opacity(0.65)).frame(width:256)
            Circle().stroke(green.opacity(0.14),style:StrokeStyle(lineWidth:1,dash:[2,5])).frame(width:290)
            ForEach(0..<3) { i in
                let color = [green, Color(red:0.86,green:0.57,blue:0.32), .white][i]
                RoundedRectangle(cornerRadius:14).fill(color)
                    .overlay(alignment:.topLeading) {
                        if i == 2 {
                            VStack(alignment:.leading,spacing:12) {
                                HStack { Mark(); Spacer(); Image(systemName:"checkmark.seal").font(.title).foregroundStyle(green) }
                                Spacer()
                                ForEach(0..<4) { j in
                                    Capsule().fill(j == 0 ? ink : mint).frame(width:[70,110,92,55][j],height:5)
                                }
                            }.padding(20)
                        }
                    }
                    .shadow(color:ink.opacity(0.13),radius:12,y:7)
                    .frame(width:156,height:194)
                    .rotationEffect(.degrees(Double(i)*13 - 19))
                    .offset(x:CGFloat(i-1)*23, y:CGFloat(i-1)*2)
            }
        }.frame(width:310,height:308).accessibilityHidden(true)
    }
}

struct Welcome: View {
    @EnvironmentObject var m: Model
    var body: some View {
        VStack(spacing:0) {
            Spacer()
            HStack(spacing:42) {
                Cover()
                VStack(alignment:.leading,spacing:16) {
                    HStack { Mark(); Text("续命").font(.system(size:22,weight:.bold)) }
                    Text("让每次工作\n都能接着做。").font(.system(size:37,weight:.bold)).lineSpacing(3)
                    Text("从一个项目开始，保存文件版本与关键决定。\n下次换个助手，打开交接页就能找到来处。")
                        .font(.system(size:14)).lineSpacing(7).foregroundStyle(muted)
                    HStack(spacing:10) {
                        Button { m.newSpace() } label: { Label("选择项目文件夹", systemImage:"folder.badge.plus") }
                            .buttonStyle(ActionStyle(strong:true))
                        Button("导入备份") { m.recover() }.buttonStyle(ActionStyle())
                    }.padding(.top,8)
                }
            }
            Spacer()
            HStack(spacing:34) {
                Label("资料保存在本机",systemImage:"internaldrive")
                Label("先预览，再收录",systemImage:"eye")
                Label("不更改项目原文件",systemImage:"checkmark.shield")
            }.font(.system(size:12)).foregroundStyle(muted).padding(.bottom,34)
        }.frame(maxWidth:.infinity,maxHeight:.infinity).foregroundStyle(ink).background(paper)
    }
}

struct Sidebar: View {
    @EnvironmentObject var m: Model
    var body: some View {
        VStack(alignment:.leading, spacing:6) {
            HStack(spacing:11) {
                Mark()
                Text("续命").font(.system(size:21,weight:.bold))
                Spacer()
                Button { m.newSpace() } label: { Image(systemName:"plus").font(.title3).padding(5) }
                    .buttonStyle(.plain).help("添加项目")
            }.padding(.bottom,16)
            Menu {
                ForEach(m.spaces) { s in
                    Button(s["name"].str + (m.selected == s.id ? "  ✓" : "")) { m.perform { try await m.reload(s.id) } }
                }
                Divider()
                Button("添加项目…") { m.newSpace() }
                Button("导入备份…") { m.recover() }
            } label: {
                HStack {
                    Image(systemName:"folder.fill").foregroundStyle(green)
                    Text(m.status["name"].str).lineLimit(1).fontWeight(.medium)
                    Spacer()
                    Image(systemName:"chevron.up.chevron.down").font(.caption).foregroundStyle(muted)
                }.padding(11).background(.white.opacity(0.8),in:RoundedRectangle(cornerRadius:9))
            }.menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize(horizontal:false,vertical:true)
            Text("工作空间").font(.system(size:11,weight:.medium)).foregroundStyle(muted).padding(.top,21).padding(.bottom,7)
            ForEach(SectionID.allCases, id:\.self) { s in
                let current = s == m.section
                Button { m.navigate(s) } label: {
                    HStack(spacing:11) {
                        Image(systemName:s.symbol).frame(width:21)
                        Text(s.rawValue).font(.system(size:14, weight:current ? .semibold : .regular))
                        Spacer()
                    }.padding(.horizontal,11).frame(height:38).contentShape(Rectangle())
                        .background(current ? green : .clear,in:RoundedRectangle(cornerRadius:9))
                        .foregroundStyle(current ? Color.white : ink)
                }.buttonStyle(.plain)
            }
            Spacer()
            HStack {
                Circle().fill(m.paused ? amber : green).frame(width:7,height:7)
                Text(m.label).font(.system(size:12,weight:.medium))
                Spacer()
                if !m.offline {
                    Button { m.performOp("capture", ["enabled":m.paused]) } label: {
                        Image(systemName:m.paused ? "play.circle" : "pause.circle").font(.system(size:19))
                    }.buttonStyle(.plain).help(m.paused ? "持续收录项目文件与选定来源" : "暂停持续收录")
                }
            }.foregroundStyle(muted).padding(.horizontal,8)
        }.padding(.horizontal,16).padding(.top,23).padding(.bottom,22).frame(width:212)
            .foregroundStyle(ink).background(rail)
    }
}

struct Root: View {
    @EnvironmentObject var m: Model
    var body: some View {
        ZStack(alignment:.top) {
            Group {
                if m.spaces.isEmpty { Welcome() }
                else {
                    HStack(spacing:0) {
                        Sidebar()
                        Divider()
                        ScrollView {
                            VStack(alignment:.leading,spacing:19) {
                                if m.offline {
                                    HStack {
                                        Tag("离线档案", amber)
                                        Text("采集和发布已关闭").foregroundStyle(muted)
                                        Spacer()
                                        Button("关联工作目录") {
                                            if let url = m.panel("选择关联目录") {
                                                m.performOp("bind",["path":url.path],message:"已关联，默认暂停收录")
                                            }
                                        }.buttonStyle(ActionStyle())
                                    }
                                }
                                switch m.section {
                                case .overview: Overview()
                                case .timeline, .versions: History()
                                case .segments: Segments()
                                case .decisions: Decisions()
                                case .handoff: Handoff()
                                case .sources: Sources()
                                }
                            }.padding(30).frame(maxWidth:1120,alignment:.leading)
                        }.id(m.section).frame(maxWidth:.infinity,maxHeight:.infinity)
                    }
                }
            }.disabled(m.busy)
            if m.busy { ProgressView().progressViewStyle(.linear).tint(green) }
            if !m.toast.isEmpty {
                Text(m.toast).padding(.horizontal,20).padding(.vertical,11).foregroundStyle(.white)
                    .background(ink,in:Capsule()).padding(.top,8).shadow(radius:4)
            }
        }.frame(minWidth:900,minHeight:625).background(paper).foregroundStyle(ink)
            .tint(green).preferredColorScheme(.light)
            .sheet(item:$m.sheet) { id in
                Dialog(id:id).environmentObject(m).preferredColorScheme(.light).tint(green)
            }
            .onChange(of:m.error) { _, e in
                guard let e else { return }
                let a = NSAlert()
                a.messageText = "操作未完成"
                a.informativeText = e
                a.addButton(withTitle:"知道了")
                a.runModal()
                m.error = nil
            }
    }
}

struct Bar: View {
    @EnvironmentObject var m: Model
    @Environment(\.openWindow) private var openWindow
    var body: some View {
        Button("打开续命") { openWindow(id:"main"); NSApp.activate(ignoringOtherApps:true) }
        if m.status.exists {
            Text(m.status["name"].str + " · " + m.label)
            if !m.offline {
                Button(m.paused ? "开启持续收录" : "暂停持续收录") { m.performOp("capture",["enabled":m.paused]) }
                Button("收录当前版本") { m.performOp("scan",message:"已收录") }
            }
        }
        Divider()
        Button("退出续命并停止收录") { NSApp.terminate(nil) }
    }
}

@main
struct XumingApp: App {
    @StateObject private var model = Model()
    var body: some Scene {
        Window("续命 · 个人工作档案", id:"main") {
            Root().environmentObject(model)
        }.defaultSize(width:1060,height:740).commands {
            CommandGroup(replacing: .help) {
                if let license = Bundle.main.url(forResource: "LICENSE", withExtension: "txt") {
                    Button("查看 AGPL-3.0 许可证") { NSWorkspace.shared.open(license) }
                }
                if let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String,
                   let url = URL(string: "https://github.com/jsjm1986/xuming/tree/v\(version)") {
                    Button("在 GitHub 查看此版本源码…") { NSWorkspace.shared.open(url) }
                }
            }
            CommandGroup(replacing:.newItem) {
                Button("添加项目…") { model.newSpace() }.keyboardShortcut("n")
                Button("导入备份…") { model.recover() }.keyboardShortcut("o")
            }
            CommandGroup(after:.newItem) {
                Button("刷新空间") { model.perform { try await model.reload() } }.keyboardShortcut("r")
                Button("搜索时间线") { model.navigate(.timeline) }.keyboardShortcut("f")
            }
        }
        MenuBarExtra("续命", systemImage:"square.3.layers.3d") { Bar().environmentObject(model) }
    }
}
