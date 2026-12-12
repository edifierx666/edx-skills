# Changelog

## 2026-12-12
- 可选交互按证据排序并统一编号，移除固定数量与重复询问，保留只读和授权边界。
- 类型和生命周期移至元数据，更新相应评测。

## 2026-11-10
- 收窄为具体界面的遗漏扫描、A/B/C 交互建议与候选确认；纯布局、保存和只读竞态修复路由到专项，不再自动扩成完整 UX 审查。
- 删除重复的 layout-contract.md 与 edit-contract.md，布局、编辑与时序规则分别以 edx-layout-blast-radius-guard、edx-editable-flow-closure 为唯一来源，并明确依赖加载与缺失处理。
- 扫描清单只保留缺口发现、证据分类和专项去向；建议与确认规则集中到主流程，候选使用独立数字编号。
- 同步触发样例与行为评测，补充只读审查和专项缺失场景。

## 2026-10-02
- Initial skill. Merges layout blast-radius and editable-flow closure, and adds an omission scan.
- After required fixes, write ABC interaction suggestions, then ask with at least 5 items under 要不要补这些交互.

