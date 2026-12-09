# 学术 PPT 生成与编辑 Skill：提交说明

## 好任务

学术 PPT 不只是把论文段落搬进文本框。实际任务同时要求：每页形成可讲的断言、数字和图表能回到来源、原图/重绘/示意图不混淆、备注提供新增信息、既有模板不被破坏、屏幕阅读器能导航、导出后没有字体/裁切问题，以及多轮修改可恢复。常见失败包括主题短语代替页主张、重复标题、图片只有文件名而没有视觉描述、阅读顺序混乱、低对比度、用新建 deck 冒充模板，以及旧 PDF/PNG 被当成本次成功预览。因此需要生成与编辑并重、证据与可访问性可检查的工具化 Skill。

## 好作品

本版恢复并保留 v2 的稳健核心：真实材料驱动、页级证据、视觉绑定、独立备注、原包局部编辑、master/layout/theme 哈希和逐页 diff。在此基础上选择性增加：

- `validate/map`：唯一句式页断言、同页 claim/evidence 绑定、图片 alt 规格提示；断言和密度是 warning，不扩张为僵硬科学门禁；
- `inspect/edit`：页级 layout/master 解析，`expected_sha256` optimistic lock，`set_text/set_alt_text/set_reading_order`，图片 alt 与来源记录，继续保留实际模板和备注；
- `audit`：确定性的实际 PPTX 标题/alt/阅读顺序代理/纯色对比度报告，明确其不是完整 WCAG 或 PowerPoint UI 认证；
- `render`：隔离 LibreOffice 转换、PDF magic 与页数验证、逐页 PNG 签名/尺寸验证和 stale preview 清理；
- `case/result`：保留原始 `output_contract` 的每个字段、原子结果、真实 sources/artifacts/changes/uncertainty，以及成功/部分/失败的清楚边界。

没有保留 v3 的“未提交逐页机器可读 review 就全部 partial”门控。实际 PNG 复核仍是必需工作流程，但作为 Agent 判断与记录，而不是让所有技术正常的运行自动降级。可访问性发现默认是可见 warning；只有任务明确选择 `--strict-accessibility` 时才成为状态门禁。

模型负责科学内容、断言与视觉复核，脚本负责可复跑的 OOXML 和产物验证。官方 Microsoft/Open XML/W3C 来源及句式标题研究的**确切应用**、证据边界和 search-text-only limitation 统一记录在 `REFERENCES.md`。

## 好效果

增益由可检查产物而非自述体现：

1. **主张可讲且可追溯**：唯一标题、页级断言、来源定位和 claim 绑定共同进入 mapping；标题风格启发式不冒充事实验证。
2. **视觉内容更可导航**：图片有实际 alt 描述；阅读顺序可显式重排并输出代理记录；可解析文本对比度低于阈值会被定位到页和 shape。
3. **模板不被误改**：起始文件及模板哈希防冲突，编辑保留页级 layout/master 和演讲备注；复杂对象不静默重建。
4. **版本可恢复**：文本、备注、图片和模板差异逐页记录，可回退到实际保存的上一版。
5. **导出结果真实**：只有当前 PPTX 产生的完整 PDF/PNG 才进入结果；失败转换不能复用 stale 文件。
6. **状态诚实而可用**：合同字段完整，正常成功不再因缺少机器 review attestation 被一律降为 partial；真实缺产物、关键结构或合同值仍会降级。

本地合成回归验证六页 PPTX 的构建、原包编辑、模板/备注保留、图片 alt、阅读顺序、可访问性错误检测、失败合同 shell、stale preview 防护和真实 PDF/PNG。一个严格可访问性模式下的正常编辑流水线可获得 `success`，用于回归“所有正常任务都 partial”的问题。测试只证明工具行为，不是平台固定案例结果、对照分数或最终成绩。
