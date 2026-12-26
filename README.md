# 续命 · Xuming

[中文](#中文) · [English](#english) · [使用手册](docs/使用.md) · [设计文档](docs/design.md)

## 中文

**换一个 AI 助手，只说一句「接着做」，它能知道从哪里开始吗？**

昨天你和 Codex 修了一个导出问题。今天打开 Claude Code，代码还在，但为什么放弃了第一个方案、哪个测试仍在失败，可能只留在昨天的对话里。

续命是一款本地运行的 macOS 应用。它把你选定的项目文件版本、助手对话、决定和测试结果放在一条时间线上。你可以生成一页 Markdown 交接说明，预览后放进项目。新助手先读这一页，需要细节时，你可以按编号回到本机档案核对原文。

### 我们的哲学

- **工作比会话长久。** 你可以更换模型、助手，甚至卸载续命。工作记录归你所有，完整备份可以用独立的 [reader.py](reader.py) 读取和恢复。
- **理解从关键时刻开始。** 了解一个人，可以先听他讲几次重要的选择。理解一项工作也一样。先看目标、转折和结果，再按需回到当时的记录。
- **解释可以变，依据要留下。** 助手说「修好了」和测试实际通过，是两件值得分别记录的事。后来的助手可以据此重新判断。

### 开始使用 · 0.2.2

需要 Apple Silicon Mac、macOS 14 或更高版本、Xcode 命令行工具，以及带 SQLite FTS5 三元组支持的 Python 3.9+。在仓库根目录运行以下命令。

```sh
./build.sh
open dist/续命.app
```

1. 选择项目，在「来源与备份」中接入需要的会话。
2. 打开「交接页」。如需附上近期对话和测试结果，勾选加入摘录，检查预览后发布到 `.handoff/NOW.md`。
3. 发布时可创建 `AGENTS.md` 和 `CLAUDE.md`，帮助兼容的助手找到交接页。打开新会话，试试「接着做」。

**隐私提醒**　完整档案和备份含明文。请在发布前审阅摘录，把个人交接页和备份留在公开仓库之外。

---

## English

**If you switch AI assistants and say “pick up where we left off,” will the next one know where to start?**

Yesterday you worked on an export bug with Codex. Today you open Claude Code. The code is still there, but the reason you dropped the first approach and the name of the failing test may be buried in yesterday’s chat.

Xuming (续命, “to keep something alive”) is a local macOS app that gives your work continuity across sessions. It brings selected file versions, conversations, decisions, and test results together on a project timeline. Review a short Markdown handoff and publish it to the project folder. The next assistant can start with that page. You can use its reference numbers to check the original records in your local archive.

### Our philosophy

- **Work outlives a session.** You own the record. Switch models, change tools, or uninstall Xuming. The standalone [reader.py](reader.py) can still read your backups and restore files.
- **Start with the turning points.** You can learn a lot about someone by hearing about a few choices that shaped their life. A project works much the same way. Start with the goal, the changes of direction, and the outcome. Look up the details when they matter.
- **Keep the evidence open to new interpretations.** An assistant saying “fixed” and a passing test are two distinct events. Preserving both lets the next person judge what actually happened.

### Get started · 0.2.2

On an Apple Silicon Mac running macOS 14 or later, install the Xcode Command Line Tools and Python 3.9+ with SQLite FTS5 trigram support. From the repository root, run the following commands.

```sh
./build.sh
open dist/续命.app
```

The interface is in Chinese.

1. Choose a project and connect a session under **来源与备份** (Sources & Backups).
2. Open **交接页** (Handoff). Opt in to include recent conversations and test results, then review the preview and publish `.handoff/NOW.md`.
3. You can also create `AGENTS.md` and `CLAUDE.md` to help compatible assistants find the page. Open a fresh session and try “pick up where we left off.”

**Privacy**  Archives and backups contain plaintext. Review excerpts before publishing. Keep personal handoffs and backups out of public repositories.
