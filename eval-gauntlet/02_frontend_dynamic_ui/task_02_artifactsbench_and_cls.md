# [02-Frontend · 原题 2] ArtifactsBench (#2) + Terminal-Bench (`cumulative-layout-shift`)

---

## 题 2A：ArtifactsBench (#2) — 角色升级与依赖图技能树交互系统
- **官方原仓**：`https://github.com/Tencent-Hunyuan/ArtifactsBenchmark` (`dataset/artifacts_bench.json`, `index=2`)
- **原题指令（Verbatim）**：
  > Make sure the generated code is executable for demonstration. Please use HTML and JavaScript to implement a character leveling up and skill tree system.
  > **Task**: Implement a character leveling system where characters can level up by collecting experience points, unlock new skills or enhance attributes.
  > **Hint**: You can use a simple experience point system and skill tree structure to manage upgrades and skill unlocking. Add comments so other developers can understand your implementation process.
- **官方核心扣分点（每项 10 分）**：
  1. **升级曲线与边界**：指数/对数经验曲线、满级上限（max level cap）、经验溢出（experience overflow）处理 + 升级动画/音效反馈；
  2. **技能树有向图结构**：多分支层级、清晰前置依赖连线可视化、节点元数据（消耗/效果/前提）；
  3. **解锁防越权校验**：严格校验等级、技能点、前置节点；禁止透支点数或跳级解锁，明确区分锁定/可解锁/已解锁三态；
  4. **属性联动与递减收益**：力量/智力等属性切实影响角色数值/视觉、支持自定义加点与上限/边际递减；
  5. **鲁棒性与洗点（Respec）**：异常输入、误点重置（Respec）恢复正确返还点数且不破坏依赖树。

---

## 题 2B：Terminal-Bench — 零 CLS（Cumulative Layout Shift）前端性能排障
- **官方原仓**：`https://github.com/harbor-framework/terminal-bench/tree/main/tasks/cumulative-layout-shift`
- **原题指令（Verbatim）**：
  > Eliminate cumulative layout shift from the website at `/app/barber-shop-site/`. You may change, replace, inline, or neutralize layout-shifting code, including third-party-style scripts, as long as the rendered site preserves the same visible elements, styling, and analytics side effects. All pages should measure zero CLS.
- **本地拉取命令**：
  ```bash
  git clone --depth 1 --filter=blob:none --sparse https://github.com/harbor-framework/terminal-bench.git
  cd terminal-bench && git sparse-checkout set tasks/cumulative-layout-shift
  ```
- **难点**：必须用真实浏览器 PerformanceObserver 测出 `CLS == 0`，同时保留全部可见元素、视觉样式和埋点副作用（不能粗暴删掉广告/第三方脚本）。
