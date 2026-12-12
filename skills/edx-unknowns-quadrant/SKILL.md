---
name: edx-unknowns-quadrant
description: "Map blind spots, assumptions and unanswered questions when a user explicitly asks for a risk scan, 盲区、四象限、还有什么没想到. Use evidence from the actual task. A request for a tutorial, ordinary implementation or a single UI fix alone does not require a full map."
---

# 未知四象限

用实际调查补足用户描述里的信息缺口。用户没有提到一件事，只能说明当前描述未覆盖，不能据此判定用户不知道、忽略或误解了它。只有用户明确表达的假设才能标成用户假设。对认知状态缺少证据时按信息来源分类，标注“是否已知未确认”。

## 调查与分类

1. 确认当前目标、阶段和明确约束。先做范围内只读调查。只有答案会改变方案、授权、数据契约或不可逆操作时才追问关键问题。
2. 根据目标查代码入口与调用、契约、测试、运行证据、相关配置和历史。涉及外部领域时查对应的可靠资料。只有当前任务确实需要，才扩展到其他模块。对照[常见盲点](references/common-blindspots.md)中的适用类别，不把清单本身当证据。
3. 将事实与决策分开。说明依据能证明的范围，推断要给依据和限制。文件、运行结果、历史决策和外部资料都需核实，模板里的例子不可移作事实。

| 象限 | 依据 | 写法 |
|---|---|---|
| I 已知的已知 | 用户明确给出的目标、约束或双方已确认的事实 | 简述目标与影响 |
| II 已知的未知 | 用户说不确定的内容，或已发现的待决策事项 | 区分待查证与待选择，说明影响 |
| III 未知的已知 | 描述中未列出但调查已证实的现有能力、约定或限制 | 说明可以利用什么、适用条件和依据 |
| IV 未知的未知 | 调查揭示且原描述未覆盖的场景、隐患或证据缺口 | 写清触发条件、可能影响、确定程度和验证办法 |

同一事实可同时支撑一个风险，引用前文即可，不重复计数。缺少证据时允许象限为空。按用户要求可改用优先级或影响排序，说明排序依据，不把认知差距当严重程度。

## 输出边界

- 区分已确认、推断、未确认和建议。默认只给地图、关键依据和覆盖盲区。用户要求推荐、路线或优先级时，另列建议并说明取舍。
- 单点问题保持简短。明确要求完整报告时参考[详细结构](references/report.md)及[虚构示例](references/examples.md)，自查时可读[反例](references/anti-patterns.md)。不预勾未做的调查，不编造耗时或覆盖率。
- 按实际需要复用接口契约技能（`edx-api-field-contract-guard`）、代码讲解技能（`edx-understanding-code-logic`）或执行路径核查技能（`edx-reachable-flow-audit`）。只引用相关结论。
- 用户只想学一个概念、明确要求直接实现或只检查界面遗漏时，按其原目标处理，无须附加四象限报告。
