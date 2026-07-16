<div align="right">

[English](./README.md) · **中文**

</div>

<br />

<div align="center">

# roam-to-logseq-db

**把 Roam Research 图谱迁移到 Logseq DB 版 —— 块引用、图片、日记完整保留。**
<br/>
以 Skill 形式（SKILL.md 格式）提供，内置转换器；原生支持 Claude Code、Codex 及任何加载 Skill 的 Agent。
<br/>
块引用 · 每日笔记 journal · 表格 · 图片本地化 · 时间戳 · 经由 Logseq 自己的 File→DB 导入器。

<br/>

<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-000?style=flat-square" alt="MIT"/></a>
<a href="SKILL.md"><img src="https://img.shields.io/badge/agent-Skill-000?style=flat-square" alt="Agent Skill"/></a>
<img src="https://img.shields.io/badge/converter-Python_stdlib_only-000?style=flat-square" alt="Python stdlib only"/>
<img src="https://img.shields.io/badge/target-Logseq_DB_v2-000?style=flat-square" alt="Logseq DB v2"/>
<img src="https://img.shields.io/badge/version-1.0.0-000?style=flat-square" alt="v1.0.0"/>

</div>

<br/>

## 它做什么

Logseq 分成了两个版本：老的 **文件 / Markdown** 版，自带「Import Roam JSON」；和新的 **DB / SQLite** 版（现在的默认版本），**根本没有 Roam 导入入口**。这个 Skill 就是来补这个空档的。它把你的 Roam JSON 导出转换成一份 Logseq **文件图**，再交给 Logseq **自己的官方 File→DB 导入器** —— 于是块引用、页面链接、每日笔记 journal、任务、表格、标题、时间戳全部存活，每一张远程图片在 Roam 服务器把它弄丢之前就被下载并本地化。

```text
安装后，在你的 Agent 对话框中：

  我把 Roam 图谱导出到了 ~/Downloads/graph.json，帮我迁移到 Logseq
```

无需 LLM key，无需第三方服务 —— 转换器是确定性的 Python；由你的 Agent 驱动流程和质检。

<br/>

## 为什么需要它

按理说这类工具应该一抓一大把 —— Roam 用户迁到 Logseq 已经好多年了。但吊诡之处在于：**Logseq 自己支持这件事，却只在老版本里。** 文件 / Markdown 版 Logseq 内建了 Roam 导入器，所以社区从来不需要单独造轮子。而大家为了性能纷纷迁过去的 DB 版，悄悄丢掉了这个能力，社区也没人补上。

| | Roam 导入 | 本工具 |
|---|:---:|:---:|
| **老的文件 / Markdown 版 Logseq** | 内建 —— 用它就好 | 不需要 |
| **新的 DB 版 Logseq（v2，默认）** | 没有 · 无社区工具 | **就是这个工具** |

<br/>

## 它保留了什么

一切让 Roam 图谱成其为 *图谱* 的东西 —— 不只是正文。

| Roam 构件 | 在 Logseq DB 中 | 说明 |
|---|---|---|
| 块引用 `((uid))` | 活的 `[[uuid]]` 引用 + `id::` | 图谱的边，被重建 —— 由零 dangling 扫描证明 |
| 页面链接 `[[Title]]` · `#标签` | 节点引用 | 按标题解析 |
| 每日笔记 | 真正的 `#Journal` 页 | 日期解析、journal-day 设定 |
| 图片 —— Firebase / 远程 | 本地 `#Asset` 节点 | **下载并本地化**，赶在链接失效之前 |
| 表格 `{{[[table]]}}` | GFM 表格 | 对角嵌套的单元格无损展平 |
| 任务 · 标题 · 高亮 · LaTeX | 原生等价物 | `^^高亮^^` 原样保留 |
| 创建 / 编辑时间戳 | `created-at` / `updated-at` | 保留，而非重置为导入时刻 |
| `roam/css` · `r/moved` · 死宏 | 丢弃 | 噪声，不是内容 |

<br/>

## 安装

clone 到你 Agent 的 Skills 目录 —— 具体路径因 Agent 而异：

```bash
git clone https://github.com/O0000-code/roam-to-logseq-db.git \
  ~/.claude/skills/roam-to-logseq-db     # Claude Code
#  ~/.codex/skills/roam-to-logseq-db     # Codex
#  ./.claude/skills/roam-to-logseq-db    # 项目级（Cursor 等）
```

转换器是 **纯 Python 标准库** —— 无需 `pip install`。唯一的一点配置成本，是那个吃文件图的导入器；[`references/toolchain-setup.md`](references/toolchain-setup.md) 覆盖两条路：**headless**（可脚本化，需要一份 Logseq 源码 checkout）和 **GUI**（任何 Logseq 桌面端里点一下，零配置）。

<br/>

## 工作原理

```text
  Roam JSON ─▶ roam_to_logseq.py ─▶ Logseq 文件图 ─▶ File→DB 导入器 ─▶ DB 图
               转换 + 图片本地化      .md + assets/     Logseq 自己的引擎
```

**文件图**是每个 Roam→Logseq 工具都会产出的通用中间态；我们把它喂给 Logseq 自己的导入器，而不是自己去写数据库。这个选择是载荷性的：直接写库那条路（`import-edn`）是纯数据库事务，全程不碰文件系统 —— 所以它**无法复制图片文件**，每张图都会显示为损坏。只有 File→DB 导入器会真正复制资产。

跑最终导入有两条路：

- **Headless** —— 用 Logseq 源码 checkout 里的 nbb 脚本 `db_import.cljs`；完全可脚本化（转换 → staging → QC → 定名）。需一次性工具链配置。
- **GUI** —— 产出文件图，然后在 Logseq 桌面端点 **Import → File to DB graph**。同一个引擎，一次点击，零配置。

完整 recipe 见 [`SKILL.md`](SKILL.md)；逐构件规则见 [`references/conversion-rules.md`](references/conversion-rules.md)；验证查询与故障排查见 [`references/qc-and-troubleshooting.md`](references/qc-and-troubleshooting.md)。

<br/>

## 为什么它不只是一个脚本

转换正文是简单的那一半。难的那一半，是 Logseq DB 里一切「和文档暗示的不一样」的地方 —— 而这个 Skill 把每一条都连同「为什么」一起内化下来，让新的一次运行不必再用踩坑的方式重新发现：

- 块引用解析成 `[[uuid]]`，**不是** Roam 的 `((uid))` —— 源码读起来是反的；只有实测能拦下来（否则会**静默断掉每一条**引用）。
- 导入到 Logseq 正打开的图之前**先退出 Logseq**，否则并发写 SQLite 会损坏它。
- 一个残留的 CLI db-worker 会返回**旧**数据、骗过你的 QC —— 两次运行之间要杀掉它。
- DB 图不能改名；blockquote 和行内开启的代码围栏会吞掉尾随的属性行；导入是非幂等的。

这就是「跑了个转换器」和「把一个 18 万块的图谱落地、零 dangling 引用、每张图都显示」之间的区别。

<br/>

## License

MIT —— 见 [`LICENSE`](LICENSE)。它站在什么之上：[`ACKNOWLEDGMENTS.md`](ACKNOWLEDGMENTS.md)。
