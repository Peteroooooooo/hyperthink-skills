# 薄任务卡（Thin Task Cards）一键点火清单

配合 `SKILL.md` + `cards/*.md` 使用。用户点击卡片时**只粘贴下面 1 句话**到聊天框，重逻辑全部由 Skill 自动接管，既保证 100% 满血触发，又不污染输入框。

## 5 张即用薄触发语（可直接复制或接入 Cosmos Studio 一键按钮）

1. **深度思考（日常复杂问答强制双路子代理对抗）**
   ```text
   启动【深度思考】深度拆解并双路对抗核验：<你的问题或决策场景>
   ```
2. **找 Bug 卡（只读深挖 P0/P1）**
   ```text
   @WebAI2PC 启动【找Bug卡】只读深挖 <目标路径或模块> 的高危安全、并发与状态机漏洞
   ```
3. **调研卡（实证架构与调用链）**
   ```text
   @WebAI2PC 启动【调研卡】梳理 <目标路径或模块> 的真实调用链、核心契约与文档偏差
   ```
4. **写码卡（先冻结契约再并发落地）**
   ```text
   @WebAI2PC 启动【写码卡】在 <目标路径或模块> 实现 <具体需求>
   ```
5. **前端卡（UI 改造与全状态边界验收）**
   ```text
   @WebAI2PC 启动【前端卡】排查/改造 <目标页面或组件> 并完成全状态边界验收
   ```

## Cosmos Studio 前端按钮配置参考（JSON）

```json
[
  {
    "id": "deep_think",
    "label": "深度思考",
    "tag": "【深度思考】",
    "mode": "readonly",
    "summary": "强制派发主解建模 + 对抗挑刺双路子代理，双重验算、核实一手数据并给出决策翻转临界点",
    "prompt": "启动【深度思考】深度拆解并双路对抗核验：{goal}"
  },
  {
    "id": "bug_audit",
    "label": "找 Bug 卡",
    "tag": "【找Bug卡】",
    "mode": "readonly",
    "summary": "三拍直切 + 五维雷达 + 全入口证伪，4~5 分钟深挖 P0/P1 真漏洞",
    "prompt": "@WebAI2PC 启动【找Bug卡】只读深挖 {target} 的高危安全、并发与状态机漏洞"
  },
  {
    "id": "deep_research",
    "label": "调研卡",
    "tag": "【调研卡】",
    "mode": "readonly",
    "summary": "按子系统并发梳理真实调用链、隐式不变量与文档偏差",
    "prompt": "@WebAI2PC 启动【调研卡】梳理 {target} 的真实调用链、核心契约与文档偏差"
  },
  {
    "id": "code_build",
    "label": "写码卡",
    "tag": "【写码卡】",
    "mode": "write",
    "summary": "先串行冻结接口契约，再互不重叠并发写码，最终实跑构建测试",
    "prompt": "@WebAI2PC 启动【写码卡】在 {target} 实现 {goal}"
  },
  {
    "id": "frontend_ui",
    "label": "前端卡",
    "tag": "【前端卡】",
    "mode": "mixed",
    "summary": "冻结 Token/Schema，重点证伪空态/报错/事件泄漏/XSS 与响应式边界",
    "prompt": "@WebAI2PC 启动【前端卡】排查/改造 {target} 并完成全状态边界验收"
  }
]
```
