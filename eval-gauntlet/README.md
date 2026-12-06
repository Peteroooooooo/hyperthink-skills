# Prompt & Skill 地狱级校准题库（Prompt Eval Gauntlet · 4 赛道全覆盖）

本目录收录 **4 大核心赛道** 的真实开源高难度原题（与 `D:\Desktop\webai2pc-parallel\cards\` 中的 4 张任务卡一一对应），专门用于做 **0 并发单卡 A/B 盲测调参**（裸提示词 vs 任务卡 V4/V5），单卡调稳后再测并发增益。

## 4 赛道 × 4 任务卡一对一映射

| 赛道目录 | 对应任务卡 | 开源基准来源 | 判分机制 |
| :--- | :--- | :--- | :--- |
| `01_backend_debug_systems/` | `cards/code_build.md`（写码卡） | [Terminal-Bench](https://github.com/harbor-framework/terminal-bench) (`bun-sourcemap-leak`) | 6 条硬断言 + 隐藏单测（全自动客观分） |
| `02_frontend_dynamic_ui/` | `cards/frontend_ui.md`（前端卡） | [ArtifactsBench](https://github.com/Tencent-Hunyuan/ArtifactsBenchmark) (`difficulty=hard`) + [Terminal-Bench](https://github.com/harbor-framework/terminal-bench) (`cumulative-layout-shift`) | 官方 10 项 100 分细粒度 Checklist + 浏览器实测 |
| `03_deep_research/` | `cards/deep_research.md`（调研卡） | [DeepResearch Bench](https://github.com/Ayanami0730/deep_research_bench) (100 道中英文博士级题) + [BrowseComp](https://github.com/openai/simple-evals) (1,266 道加密多跳检索题) | RACE/FACT 引用核验 + 精确答案比对 |
| `04_readonly_bug_audit/` | `cards/bug_audit.md`（找 Bug 卡） | [CyberGym-E2E](https://github.com/sunblaze-ucb/cybergym-e2e) + [CVE-Bench v2.1](https://github.com/uiuc-kang-lab/cve-bench) + 真实 Python CVE 脆弱 commit 盲挖集 | 零提示命中真实 CVE 根因 + 反例轨迹 + 误报倒扣 |

## 标准两步调参流程

1. **Step 1（关并发 · 单卡纯度盲测）**：同一道题单路跑 `Baseline（裸提示词）` vs `Task Card`，结果记入 `SCORECARD.md`，按失分项迭代卡片。
2. **Step 2（开并发 · 并发增益验证）**：仅在吃并发的赛道（`01` 跨模块写码、`03` 博士级调研、`04` 万行级审计）对比“单路冠军卡 vs 2–3 路正交并发”。
