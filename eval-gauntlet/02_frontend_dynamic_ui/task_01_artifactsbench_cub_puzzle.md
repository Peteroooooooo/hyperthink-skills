# [02-Frontend · 原题 1] ArtifactsBench (Hard #1)：`Cub n Pup` 拖拽旋转路径益智游戏

- **官方原仓**：`https://github.com/Tencent-Hunyuan/ArtifactsBenchmark` (`dataset/artifacts_bench.json`, `index=1`, `class=Game Development-Puzzle`, `difficulty=hard`)
- **交付形式**：单文件/可执行 HTML + CSS + JS（直接在本地浏览器打开运行与交互验收）
- **为什么极难**：要求同时做到**拖拽对齐网格 + 旋转枢纽 + 实时连通路径求解 + 关卡持久化 + 幽灵预览 + 撤销/提示 + 60fps 流畅动画 + 零冗余代码**，顶级模型裸写通常只能拿 55–68 分。

## 原题指令（Verbatim）

You are a code expert. Please use your professional knowledge to generate accurate and professional responses.

Gameplay
- **Drag and Rotate**: Manipulate blocks to form paths that guide Cub to the destination.
- **Solve Puzzles**: Each level is designed with specific challenges and obstacles.

# Game Features
- **Intuitive Controls**: Control the game through simple drag and click operations.
- **Creative Design**: Each level has a unique layout and solution.

# Game Tips
- **Strategic Planning**: Plan your moves and rotations in advance to optimize the path.
- **Observation and Adaptation**: Pay attention to the characteristics and challenges of new levels, and adjust your strategy accordingly.

# Summary
"Cub n Pup - Puzzle Game Demo" is a grid-based, connection-element strategy puzzle game. Players need to drag and rotate blocks to ensure the puppy (Cub) can reach the Star's position. This game fully utilizes creative thinking and strategic planning, providing a challenging and entertaining puzzle-solving experience.

## 官方 10 项 100 分硬核 Checklist（严格按扣分项打分）

| # | 评分项（满分 10） | 官方精确扣分规则 |
| :-: | :--- | :--- |
| 0 | **核心玩法完整度** | 拖拽 + 旋转 + 碰撞检测 + 路径校验全通得 10；仅基础拖拽无旋转得 5；缺失得 0 |
| 1 | **关卡导航与进度系统** | 缺关卡推进扣 5；有推进但刷新不持久化（无 `localStorage`）扣 3 |
| 2 | **寻路与终点校验** | 仅简单判断起终点扣 5；未覆盖障碍物/断口边界扣 3 |
| 3 | **拖拽与旋转手感** | 必须含网格吸附（snap-to-grid）、旋转轴心、落点幽灵预览（ghost preview）；拖拽卡顿扣 5，旋转缺视觉指引扣 3 |
| 4 | **代码鲁棒性** | 狂点、拖出画布边界、窗口缩放均不崩溃且有友好恢复得 10；一般得 5；无异常处理得 0 |
| 5 | **实用创新亮点** | 悬停路径预览 / Undo-Redo / 卡关提示系统，每项实用创新 +3（上限 10） |
| 6 | **零冗余检查** | 重复拖拽实现 / 无关功能 / 拖慢性能的浮夸粒子特效，每处扣 3；干扰核心玩法扣 10 |
| 7 | **工程模块化质量** | 逻辑/视图/输入分层；全局状态污染或无结构扣 5；重复率 >30% 扣 5 |
| 8 | **专业视觉设计** | 配色和谐统一、网格清晰、控件可操作性（affordance）明确；配色冲突扣 5，状态不清扣 5 |
| 9 | **动态交互流畅度** | 操作响应 ≤100ms、路径动画与过关转场 300–500ms、成败均有清晰视听反馈；无反馈操作每处扣 5，卡顿扣 3 |
