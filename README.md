# HyperThink Skills — 通用认知底座与 4 赛道实证调优技能库

**Empirically Benchmarked Cognitive Core & 4-Card Task Routing Skills for Gemini Tasks / WebAI2PC**

一套面向本地工程、深度调研与自动化排错的高密度 Agent 技能库。摒弃冗长套话和一刀切提示词，通过 **4 大地狱级开源基准盲测（Eval Gauntlet）** 持续 A/B 校准，用真实失分点驱动规则迭代。

---

## 核心架构：1 套通用认知底座 + 4 张按需加载超薄子卡

- **1 套通用认知底座（`skill/SKILL.md`）**：沉淀跨领域通用的五条硬核认知算子——**高熵锚点直切**、**按探索度自适应节奏**（本地确定性任务极速 3 拍，开放多跳调研不设早停借口）、**强制反向证伪 + 实机闭环**、**遇阻双破局（邻域横移 + 热门硬拉黑）**、**高思考短触发与诚实校准**，并内置并发门禁与终态硬验收规则。
- **4 张按需加载超薄子卡（`skill/cards/*.md`）**：按场景路由，每次仅加载命中的 1 张卡片，控制上下文开销的同时锁死领域特有边界：

| 场景 | 薄触发标签 | 子卡文件 | 核心职责 |
| :--- | :--- | :--- | :--- |
| **后端/系统写码与重构** | `【写码卡】` | `skill/cards/code_build.md` | 冻结接口与跨特性不变量 → 互不重叠并发落地 → 对抗边界自测闭环 |
| **前端 / UI 开发与排查** | `【前端卡】` | `skill/cards/frontend_ui.md` | 冻结 Token/Schema → 严格模块分层 → 浏览器 E2E 无头烟测 + 防热区遮挡 |
| **深度调研 / 多跳检索** | `【调研卡】` | `skill/cards/deep_research.md` | 稀缺线索齐射 → 一手全文深读 → 死胡同硬拉黑 + 锚点反转 → 零乱猜校准 |
| **深水找 Bug / 安全审计** | `【找Bug卡】` | `skill/cards/bug_audit.md` | 三拍直切 + 五维雷达 → 全入口守卫反向证伪 → 精确行号与反例轨迹 |

---

## 目录结构

```text
hyperthink-skills/
├── skill/                          # 生产级技能本体（可直接导入 Gemini Tasks / WebAI2PC）
│   ├── SKILL.md                    # 通用认知底座与并发编排协议
│   ├── THIN_CARDS.md               # 4 张薄任务卡一键点火清单与 Studio 按钮 JSON 配置
│   └── cards/                      # 按需加载的 4 张超薄场景子卡
│       ├── code_build.md
│       ├── frontend_ui.md
│       ├── deep_research.md
│       └── bug_audit.md
└── eval-gauntlet/                  # 4 赛道 A/B 盲测校准题库与实证记分卡
    ├── README.md                   # 赛道映射与两步调参流程（单卡盲测 → 并发增益）
    ├── SCORECARD.md                # 全量 A/B 盲测得分、耗时、效率与迭代记录
    ├── 01_backend_debug_systems/   # 写码赛道（Terminal-Bench + 自建 MVCC/WAL 20 测）
    ├── 02_frontend_dynamic_ui/     # 前端赛道（ArtifactsBench + CLS 实测与产物）
    ├── 03_deep_research/           # 调研赛道（DeepResearch Bench + BrowseComp 加载器）
    └── 04_readonly_bug_audit/      # 审计赛道（零提示 CVE 盲挖题库与评分标准）
```

> 说明：为保持仓库精简并避免第三方源码版权冲突，`eval-gauntlet/04_readonly_bug_audit/repos/` 等本地克隆的第三方开源目标仓已由 `.gitignore` 排除，可按题库说明一键 `git clone` 复现。

---

## 4 张子卡实证迭代成果（摘自 `eval-gauntlet/SCORECARD.md`）

晋级硬门槛：同等耗时下得分提升 `≥ +8 分`，或同等得分下耗时缩短 `≥ 25%`，或误报/幻觉严格下降且无回归。

| 赛道与子卡 | 基准题目 | Baseline（裸提示词） | 优化后任务卡 | 关键实证收益 |
| :--- | :--- | :--- | :--- | :--- |
| **01-写码卡**<br>`code_build.md` | `mvcc_wal_20tests`<br>电子表格引擎（36 测）<br>MiniSQL（23 测） | 100 分 / 4.00 min<br>35/36 / 8.90 min<br>23/23 / 6.15 min | **100 分 / 2.80 min**（v1）<br>**36/36 / 5.65 min**（V3）<br>**23/23 / 4.80 min**（V3.1） | 耗时缩短 **22%–36.5%**，效率提升高达 **+43%**，电子表格引擎由 35/36 升至 **36/36 满分** |
| **02-前端卡**<br>`frontend_ui.md` | `artifacts_#1_cub_puzzle`<br>ChronoBoard<br>NodeFlow | 86 分 / 4.70 min<br>100 分 / 10.55 min（V2）<br>100 分 / 3.95 min | **96 分 / 7.10 min**（v1）<br>**100 分 / 7.95 min**（V3）<br>90 分 / 3.27 min（V3.1 → V3.2） | ArtifactsBench **+10 分**并现场 E2E 抓修空指针；V3 保持满分且提速 **24.6%**；据此沉淀 **V3.2 防热区遮挡补丁** |
| **03-调研卡**<br>`deep_research.md` | `browsecomp_seed2026_5q`<br>`browsecomp_seed7777_5q` | 40 分 (2/5) / 10.2 min<br>80 分 (4/5) / 14.9 min（V2） | **60 分 (3/5) / 9.2 min**（V2）<br>**80 分 (4/5) / 14.1 min**（V3-DeepRead） | `seed2026` **+20 分**且更快；`seed7777` 达成 **4/5、0 错答**，单位时间效率最高（**5.67 分/min**） |
| **04-找Bug卡**<br>`bug_audit.md` | `urllib3_2.0.6_blind` | 100 分 (5/5 CVE) / 2.4 min | **100 分 + 独家真 Bug** / 3.0 min（V4-Apex） | 命中全部 5 个历史 CVE，零误报，并**独家实挖** `ProxyManager` 跨主机 `Host` 覆写污染（`poolmanager.py:608-616`） |

完整逐轮日志与反面实证（如强压极速早停导致调研得分暴跌）见 [`eval-gauntlet/SCORECARD.md`](eval-gauntlet/SCORECARD.md)。

---

## 一键薄触发用法

将 `skill/` 目录导入支持 Agent Skills 的环境（如 Gemini Tasks / WebAI2PC）后，对话时只需粘贴 **1 句薄触发语**，重逻辑由底座与对应子卡自动接管（完整 JSON 按钮配置见 [`skill/THIN_CARDS.md`](skill/THIN_CARDS.md)）：

```text
@WebAI2PC 启动【找Bug卡】只读深挖 <目标路径或模块> 的高危安全、并发与状态机漏洞
@WebAI2PC 启动【调研卡】梳理 <目标路径或模块> 的真实调用链、核心契约与文档偏差
@WebAI2PC 启动【写码卡】在 <目标路径或模块> 实现 <具体需求>
@WebAI2PC 启动【前端卡】排查/改造 <目标页面或组件> 并完成全状态边界验收
```
