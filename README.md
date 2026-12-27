# 续命 · Xuming

**一个独立于 Harness 的 Runtime，最小可以小到什么程度？**

*How small can a runtime be if it has to outlive every harness?*

[中文](#中文) · [English](#english) · [下载与实验](#运行实验) · [Download and try it](#run-the-experiment) · [参与讨论 / Join the discussion](https://github.com/jsjm1986/xuming/issues)

## 中文

### 缘起

做一个思想实验。你和各种 AI 助手一起工作了十年。明天，所有用过的工具都消失了，旧账号也无法登录。一年后，你在一台新电脑上，打开一个今天还不存在的助手，带来一份自己保管的资料，对它说「接着做」。

**这份资料里必须有什么？**

新模型也许能重新写出同一段程序。它能知道你当年为什么删掉它吗？

假设两个项目最终留下完全相同的代码，都关掉了云端同步。一个项目当年遇到网络故障，另一个项目向用户承诺过数据永不离开设备。今天网络恢复了。面对同一份代码，下一步应该完全不同。如果那段经过没有留下，再强的推理也无法从相同的输入里分辨这两段历史。

这就是「续命」这个名字的来历。我们希望一项工作能活得比用来完成它的任何一款工具都久。

这里把负责组织上下文、调用模型、使用工具的程序称为 **Harness**。我们暂时把换掉 Harness 后，仍需有人承担的连续性职责叫作 **Runtime**。这个定义刻意留了一个空位。最后还需要一个叫 Runtime 的独立程序吗？

### 一次次把东西拿掉

**先拿掉 Agent、Task、Memory。** 十年后的工具可能根本没有这几个概念。我们能否只保留当时说过的话、改过的文件、做过的选择和实际发生的结果？新的助手可以按自己的方式理解它们。我们甚至把 Runtime 这个词也划掉，纸上只剩下 `Harness + Data`。

可是几份孤立的资料并没有告诉我们它们之间的关系。于是我们试过一种很小的约定，`Data + Link`。原信是一份 Data，回信是另一份，Link 把两者连起来。

**再拿掉独立的 Link。** 如果回信里已经写着原信的地址，单看存储形式，似乎又可以只剩下 `Data`。只要地址在迁移后依然有效，「谁回复了我」的索引随时可以重建。但谁有资格说「这封信推翻了上一次决定」？原系统给出的回复关系、读者推断的纠正关系、用户明确撤销一项决定，三者的依据和效力都不同。把 Link 写进 Data 很容易。难的是让后来的读者知道，谁在什么情况下作出了这个判断。

**假设存储已经完美。** 写进去的每个字节都能永久保存、跨设备寻址。可是谁负责把那次失败的尝试写进去？谁有权让下一个助手看到它？如果十年间每个人都留下了不同的摘要，第一次来的人该从哪一份读起？到这里，采集、权限和入口又回到了问题里。

### 为什么绕了一圈又回到 Event

上午九点和下午五点，同一个路径下的文件内容完全相同。中间有两种可能。

- 这段时间没人碰过这个文件。
- 有人改了它，跑了一次测试，发现数据会丢失，于是恢复了原文。

只看两次快照，连这次尝试是否发生过都无法判断。假如那次测试和对应版本被记录下来，下一位接手者就有机会避开同一个坑。

于是我们把三个问题拆开。**内容**回答「这些字节是否相同」。**Event** 回答「哪个来源在什么时候留下了什么记录」。**对象的连续性**回答「为什么相信这仍是那份文件」。移动、复制、另存和独立创作都可能留下相同的字节。路径和内容摘要各自只能解释一部分。证据不足时，允许关系暂时未知。

目前尝试给每次记录一个随档案迁移的身份，保留来源、发生时间和收录时间、顺序、格式、内容及引用。助手说「已删除」可以是一条记录。文件系统随后观察到什么，要另记。哪些记录能让一项决定生效，也要由读者能核实的规则来判断。

### 十年的时间线，谁来挑出那几分钟

认识一个人时，我们会先听他讲几次重要的选择。如果他愿意，也留下了当年的信、照片或录像，我们可以回到某一天，看看他当时知道什么，为什么这样选。

可如果还不了解这个人，怎么知道哪一天值得看？

同一段离职经历，写简历时也许只需要一个日期，理解他为什么再也不愿意创业时却可能需要那一整年。**一件事的重要程度，常常要等问题出现后才知道。**

我们想把整理分散到三个时刻。事情发生时，尽量保留获准记录的原文、版本和出处。一段工作告一段落时，提炼目标、尝试和转折，留下回到原件的线索。新问题出现时，允许新助手越过旧摘要，沿证据重读。每次提炼也可以记作一个 Event。我们可以修正今天的判断，同时保留当初作出判断的理由。

### 谁来生成第一个视图

我们设想，文件版本、时间线、知识库和助手的记忆，都可以是同一份历史的不同读法。新的视图带着自己的问题来，挑选它认识的来源和格式，解释相应的记录，并说明还有哪些材料读不懂。由此又多了一道难题。

**如果连视图的定义也是 Event，一个从未见过这个空间的 Harness，怎么找到描述第一个视图的那条 Event？**

目前的实验把这个循环截在两个地方。

1. **给程序一个起点。** 建立空间时写入空的发布记录。一小段已经知道档案格式的程序，能在没有模型、没有旧摘要时读出已收录版本、用户确认的决定和采集缺口。独立的 [reader.py](reader.py) 可以在应用被卸载后校验备份、读取记录、恢复文件。
2. **给已有的 Harness 一个起点。** 用户预览并同意后，本地程序把选定的视图写成普通的 `.handoff/NOW.md`。可选的 `AGENTS.md` 和 `CLAUDE.md` 告诉兼容的工具从哪里开始。我们借用了工具已有的发现约定。入口没有消失。

**这一步只验证了设想的一部分。** 当前工作仍在普通文件夹里进行。旁边的程序读取选定的本地记录，用 SQLite 保存历史。两次检查之间的变化可能漏掉。交接摘录按规则从最近 500 条对话中选择，加入摘录需要逐次确认。这里还没有一个能从十年历史里可靠找出任意关键节点的算法。

### 用续命接手续命的开发

在一次实验里，我们按 **Codex → Claude Code → Codex** 的顺序接力。后两次使用全新会话，各自收到的用户输入都只有「接着做」。它们可以读项目源码、测试、自动生成的导航和经脱敏的交接页。实验脚本在两轮之间收录可见对话和验证结果，再生成下一页。没有递交完整聊天记录，也没有人补写上一轮的工作总结。

| 接手者 | 它实际做了什么 | 仍然缺了什么 |
| --- | --- | --- |
| Claude Code | 发现连续几轮「接着做」会把原始目标挤出交接页。复现后修改筛选规则，测试从 58 项增至 59 项。 | 能说出项目目标。由于摘录截断，没能还原上一轮具体修复了什么。 |
| 新的 Codex | 准确说出了 Claude Code 刚修的问题，又发现筛选前的 20 段上限和同一段内反复说「继续」造成的遗漏。加入回归用例后，60 项测试通过。 | 再生成下一页时，前两轮的完成记录仍在时间线中，却都没有入选。 |

最值得讨论的是最后一列。**用户只说了「接着做」的那一轮，可能恰好是助手做出最重要修改的一轮。** 我们根据用户有没有提出新要求来筛选工作段，保住了目标，也漏掉了成果。一次成功接手，和一段工作能够连续传递十次，是两个需要分别验证的问题。

[查看相关测试](tests/test_excerpts.py) · [查看视图生成规则](relay/views.py) · [数据与恢复](docs/01-data.md) · [设计目标与现有实现](docs/design.md)

### 还可以再拿掉什么

我们目前的猜想是，最小 Runtime 可能收敛为一小组读写约定。用户带走有出处的历史、可解析的引用和一个能被发现的起点。采集器、索引、提炼程序和助手都能换掉。判断一项约定能否删除时，我们还得看，删掉以后是否又要用户亲自补一段说明，或者要求每个 Harness 重做同一件事。

这只是一个待验证的猜想。我们想邀请大家继续拆这个问题。

- **采集。** 不改动 Harness，又不接管它的每一次写入，哪些事实注定会漏掉？最少需要写入方配合什么？
- **解释。** 两个助手可以不同意一项决定背后的原因。为了让它们都尊重后来的撤销，哪些语义必须共同承认？
- **自举。** 如果去掉固定的交接文件，陌生的 Harness 能从哪里安全地发现第一条记录？这个约定由谁维护？
- **替换。** 如果把「续命」也删掉，另一套独立实现只靠用户带走的数据，能接续多少工作？哪些职责还偷偷依赖着原来的程序？

最欢迎的是能改变我们判断的反例。试着拿掉一个约定，给出两段剩余记录完全相同、下一步却应当不同的历史。或者写一个更小的读取器，让我们看到哪个约定其实可以省掉。[把实验或反例写进 Issues](https://github.com/jsjm1986/xuming/issues)。请用虚构样本保护个人资料。

### 运行实验

**[下载续命 0.2.2 · macOS ZIP](https://github.com/jsjm1986/xuming/releases/download/v0.2.2/Xuming-macOS-arm64.zip)** · [发布说明与校验值](https://github.com/jsjm1986/xuming/releases/tag/v0.2.2)

适用于 Apple Silicon Mac、macOS 14 及以上。应用调用本机 Python 3.9+，需要 SQLite FTS5 三元组支持。使用 Homebrew 时可运行 `brew install python@3.12` 安装。安装包使用本地签名，未经 Apple 公证。若 macOS 提示无法验证开发者，请先核对来源并阅读 [Apple 安全说明](https://support.apple.com/zh-cn/102445)。

1. 解压，将 `续命.app` 拖到「应用程序」并打开。点「选择项目文件夹」，核对范围后建立档案。
2. 在「来源与备份」中连接 Codex、Claude Code 或 OpenCode。点「立即同步」，或按需开启持续收录。
3. 在「交接页」选择要加入的摘录，检查预览，点「发布到项目」。可勾选创建缺少的导航文件。
4. 在同一项目打开一个新会话，只说「接着做」。观察它先读了什么、能否说出上一轮的结果，以及下一步有没有做对。

完整档案和备份含明文。请先用测试项目，避免把交接页和个人资料提交到公开仓库。[使用与构建手册](docs/使用.md)

下载源码后，也可以在仓库根目录单独运行[摘录测试](tests/test_excerpts.py)。其中一个用例模拟连续 24 次接手，检查最初的请求和最后一次回复是否保留。试着换一种筛选规则，观察倒数第二次的成果去哪了。

```sh
python3 -B -m unittest -v tests.test_excerpts
```

### 转载与改编

代码采用 [GNU AGPL v3](LICENSE)（AGPL-3.0-only）。README 和设计文档的原创文字采用 [CC BY-SA 4.0](docs/LICENSE.md)。欢迎转载、翻译、批评或提出另一套设计。分享改编版时请标明修改，按相同或兼容许可发布。可用下方署名并补充修改说明。

> [《续命 · 一个独立于 Harness 的 Runtime，最小可以小到什么程度？》](https://github.com/jsjm1986/xuming#中文) · © 2026 jsjm1986 · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)

---

## English

### Where this started

Imagine working with AI assistants for ten years. Tomorrow, every tool you used disappears. You lose access to the accounts, too. A year later, on a new computer, you open an assistant that doesn't exist today. You give it an archive you kept yourself and say, “Pick up where we left off.”

**What has to be in that archive?**

A new model might be able to write the same program again. Could it tell you why you deleted it?

Consider two projects with identical code. Both have cloud sync turned off. One team turned it off during a network outage. The other promised its users their data would never leave the device. Connectivity is back. Should sync come back on? If the reasons disappeared, any model working from those files alone would see exactly the same evidence in both cases.

The Chinese name **续命** means “to keep something alive.” We'd like a piece of work to outlive every tool used to make it.

We use **harness** for the software that assembles context, calls a model, and runs tools. For now, **runtime** is our name for the responsibilities that remain when you replace the harness and want the work to continue. Whether those responsibilities add up to a separate program is an open question.

### What can we take away?

**Start by removing Agent, Task, and Memory.** A tool built ten years from now might have no use for those categories. Could we keep what people said, the files they changed, the choices they made, and the outcomes they observed? A future reader could interpret that history on its own terms. At one point we crossed out “runtime” too. All that remained on the page was `Harness + Data`.

A pile of isolated records gives us little sense of how they fit together. So we considered a small vocabulary, `Data + Link`. A letter and a reply are two pieces of data. A link connects them.

**Now remove Link as a separate object.** If the reply carries the address of the original letter, perhaps storage needs only `Data`. As long as addresses survive migration, we can rebuild an index of replies whenever we need one. But who gets to say that the reply reverses an earlier decision? A reply header, a reader's interpretation, and an explicit revocation by the person who made the decision carry different weight. Putting a link inside data is easy. Preserving who made a judgment and on what grounds is harder.

**Grant ourselves perfect storage.** Every byte we write will survive and remain addressable across machines. Who makes sure the failed attempt ever gets written down? Who decides whether the next assistant can see it? After a decade of competing summaries, where does a stranger start? Capture, access, and discovery have all crept back into the design.

### How we came back to events

At 9 a.m. and 5 p.m., a file contains exactly the same bytes. Two histories fit those snapshots.

- Nobody touched the file.
- Somebody changed it, ran a test, discovered the change would lose data, and restored the original.

The snapshots can't even tell us whether the experiment happened. A record of the test tied to the version it ran against could save the next person from repeating it.

We found it useful to separate three questions. **Content** asks whether the bytes match. An **event** tells us what a particular source recorded and when. **Continuity of identity** asks why we believe this is still the same document. Moving, copying, saving under a new name, and independently creating a file can all leave identical bytes. Sometimes the honest answer about identity is “unknown.”

Our implementation gives each record an identity that travels with the archive. It keeps the source, event time when known, capture time, ordering, format, content, and references. An assistant saying “deleted” is one observation. What the filesystem shows afterward is another. Readers also need rules for deciding which records can change a decision's status.

### Who picks the few minutes that matter?

When you meet someone, you might hear about a few choices that shaped their life. With their permission, a letter, a photograph, or a recording might take you back to a particular day. What did they know then? Why did that choice make sense?

But before you know someone, how do you know which day to ask about?

The day someone left a job might take up one line on a résumé. To understand why they never wanted to start a company again, you might need the whole year. **What matters often becomes clear only when someone asks a new question.**

We'd like to spread the work over time. At capture, preserve the material we're allowed to keep, its version, and its origin. At a pause in the work, identify the goal, attempts, and turning points, with a way back to the originals. When a new question arrives, let a new reader go beyond the old summary. Making a summary can itself be an event. That gives us a record of what people believed at the time, even when we revise our understanding later.

### Who creates the first view?

We imagine file versions, a timeline, a knowledge base, and an assistant's memory as different ways of reading the same history. Each view could choose the sources and formats it understands, interpret the relevant records, and say what it couldn't read. This leaves a bootstrap problem.

**If the definition of a view is itself an event, how does a harness that has never seen the archive find the event that describes the first view?**

For this experiment we broke the loop in two places.

1. **A starting point for software.** Creating a workspace writes an empty publication record. A small reader that knows the archive format can surface captured versions, confirmed decisions, and gaps without a model or a previous summary. The standalone [reader.py](reader.py) can verify backups, read records, and restore files even after Xuming is gone.
2. **A starting point for existing harnesses.** After the user reviews and approves a view, a local program writes it to `.handoff/NOW.md`. Optional `AGENTS.md` and `CLAUDE.md` files point compatible tools there. This borrows a discovery convention the tools already have. We still depend on that convention.

**This tests only part of the idea.** Work continues in an ordinary folder. A local process observes selected sources and keeps a history in SQLite. It can miss changes between checks. Handoff excerpts are selected by rules from the most recent 500 dialogue records and require approval each time. Finding an arbitrary turning point in ten years of history remains an open problem.

### Using Xuming to continue work on Xuming

One trial ran **Codex → Claude Code → Codex**. The last two sessions started fresh. Each received the same three Chinese characters, `接着做` (“pick up where we left off”). They had the source, tests, generated navigation files, and a redacted handoff. Between sessions, a script captured visible messages and verification results and generated the next page. Neither session received a full transcript or a hand-written account of the previous work.

| Session | What it did | What slipped through |
| --- | --- | --- |
| Claude Code | Found that repeated requests to continue could push the original goal off the page. It reproduced the failure, changed the selection rule, and took the suite from 58 to 59 tests. | It understood the goal. A truncated excerpt left it unable to identify the previous fix. |
| Fresh Codex | Identified Claude Code's fix, then found a 20-segment cutoff and a second case involving repeated requests within one segment. All 60 tests passed after the changes. | When we generated the next page, both earlier completion reports were still in the timeline but absent from the page. |

The most interesting result is in the last column. **The session in which the user says the least may be the one in which the assistant makes the most consequential change.** Filtering segments by whether the user added a new request preserved the goal and lost part of the progress. A single successful handoff tells us little about what will survive ten in a row.

[Regression tests](tests/test_excerpts.py) · [View selection](relay/views.py) · [Data and recovery](docs/01-data.md) · [Design goals](docs/design.md) (design documents in Chinese)

### What else can we remove?

Our working hypothesis is that a minimal runtime might come down to a handful of conventions for reading and writing. The user takes away a history with provenance, references that still resolve, and a discoverable starting point. The collector, index, summarizer, and harness can all change. Every time we remove a convention, we need to ask whether we just handed the work back to the user or made every harness implement it again.

Here are four ways to challenge that hypothesis.

- **Capture.** If the harness stays unchanged and we don't intercept every write, what will we inevitably miss? How little cooperation could we ask of the writer?
- **Interpretation.** Two assistants can disagree about why a decision was made. What must they agree on to honor its later revocation?
- **Bootstrap.** Take away the fixed handoff file. Where could a new harness safely discover its first record? Who would maintain that convention?
- **Replacement.** Delete Xuming too. How much work could an independent implementation recover from the user's data alone? What still depends on the original program?

We'd especially like counterexamples. Remove one convention and show us two histories that leave identical records yet demand different next steps. Or build a smaller reader that shows us what we could drop. [Share an experiment or a counterexample in Issues](https://github.com/jsjm1986/xuming/issues). Please use synthetic examples to protect private information.

### Run the experiment

**[Download Xuming 0.2.2 for macOS (ZIP)](https://github.com/jsjm1986/xuming/releases/download/v0.2.2/Xuming-macOS-arm64.zip)** · [Release notes and checksum](https://github.com/jsjm1986/xuming/releases/tag/v0.2.2)

Requires Apple Silicon, macOS 14 or later, and a local Python 3.9+ with SQLite FTS5 trigram support. With Homebrew, use `brew install python@3.12`. This build is ad hoc signed and has not been notarized by Apple. If macOS cannot verify the developer, check the source and read [Apple’s guidance](https://support.apple.com/en-us/102445).

1. Unzip the download, drag `续命.app` into Applications, and open it. Click **选择项目文件夹** (Choose Project Folder), review the scope, and create the archive.
2. Under **来源与备份** (Sources & Backups), connect Codex, Claude Code, or OpenCode. Click **立即同步** (Sync Now) or opt in to continuous capture.
3. Under **交接页** (Handoff), select excerpts, review the preview, and click **发布到项目** (Publish to Project). You can also create missing navigation files.
4. Open a fresh session in that project. Say only “pick up where we left off.” What does it read first? Can it identify the previous result and take the right next step?

Archives and backups contain plaintext. Start with a test project. Keep handoffs and personal data out of public repositories. [Usage and build guide in Chinese](docs/使用.md)

To work from source, clone this repository and run the commands below at its root. The [excerpt tests](tests/test_excerpts.py) work without the GUI. One test simulates 24 consecutive handoffs. Try changing the selection rule and see what happens to the second-to-last result. Building the app also requires the Xcode Command Line Tools.

```sh
python3 -B -m unittest -v tests.test_excerpts
./build.sh
open dist/续命.app
```

### Sharing and adapting this essay

The code uses [GNU AGPL v3](LICENSE) (AGPL-3.0-only). Original prose in the README and design documents uses [CC BY-SA 4.0](docs/LICENSE.md). Translations, critiques, and alternative designs are welcome. When sharing an adaptation, indicate what you changed and use the same or a compatible license. You can copy the credit below and add a note about your changes.

> [Xuming · How small can a runtime be if it has to outlive every harness?](https://github.com/jsjm1986/xuming#english) · © 2026 jsjm1986 · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
