# 生物机制与通路图绘制 Skill：3.0 修订说明

## 修订依据

1.0 Attempt `151489` 的 Harbor 最终分为 55.6667；2.0 Attempt `151700` 为 65.3333，提高 9.6666 分。平台未提供逐项评审文本，因此不把提升归因于某个单一功能，也不据此保证 3.0 提分。

2.0 已改进双向/反向关系、动态图例、单位色标、深色节点标签和留痕编辑。代码复核仍发现一个影响完整交付的缺口：规格校验、渲染、mapping 和 result.json 需要 Agent 分步手工拼装，容易漏掉 output_contract 字段或导出检查；数据值也需要手工转录。

## 本轮实质改动

- 新增 `run`：一次命令生成 pathway.svg/png/pdf、pathway_spec.json、mapping.json、validate.json、render_report.json 和 result.json。
- `result.json` 自动保留 case_id 与全部 output_contract 字段；案例特有字段由规格 `result_fields` 显式提供，缺失时置空、说明并标为 partial，不编造内容。
- 新增 `import-data`：从实际 CSV/JSON 列导入有限数值、单位与行级来源；不完整行和非数值直接报错。
- 新增实体 ID、重复数据编码和显式坐标边界检查；无显式 rank 时利用有向关系生成稳定布局顺序。
- 固定 SVG 哈希盐、去除动态日期元数据并自动创建输出目录；重复渲染结果可字节级比较。
- 导出检查覆盖文件非空、SVG 真实文本和必要图层，失败进入结构化状态和错误记录。

## 验证范围

本地合成回归验证了 CSV 导入、完整契约成功交付、缺字段 partial、真实 SVG/PNG/PDF、来源映射和重复渲染一致性。同一规格两次 SVG 的 SHA256 均为 `44317984c72cce7a742641245c2c38e6ed65567c773578d98bedec5cc0201002`。这些结果是开发测试，不是固定案例答案或本轮平台成绩；正式效果以重新提交后的 Harbor 评测为准。