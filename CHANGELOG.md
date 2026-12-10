# 技术变更记录

本文件只记录代码、接口和验证变化，不记录或推断平台分项评分。

## 2026-12-10：第五提交候选

- 数值 x 折线按 x 升序连接，源缺失 y 保留断线；分类折线保留类别顺序。
- 自动图例配色不再在 8 个系列后循环复用；图例与图元共用同一面板色板，多面板图表支持 `layout.columns`。
- 新增按需 EPS 和 RGB/CMYK TIFF 导出、实际文件回读、通用出版参数预设和 `export_report.json`；默认 SVG/PDF/PNG 链路不变。
- 多页 PDF 增加导航联系表；完整分辨率页仍是视觉复核依据。
- 每条 schematic 关系增加 SVG path 映射检查；多面板合同的 `entities`/`relations` 根字段与展开清单一致。
- 修复合同 `const` 文件数组、显式面板全局越界、XLSX 空白行物理行号、SVG viewport/viewBox 尺寸和 pt/px/viewBox 重复换算；散点图例不再产生零宽伪线。
- 新增 `examples/panels`、`self_check.py` 和本维护记录。

## 2026-12-09：第四提交候选

- 增加通用 schematic/mechanism/process 多面板和跨面板关系。
- PDF 准备阶段自动选择并渲染任务相关图页；必需视觉来源必须具有有效复核记录。
- 修复内联样式编辑、带点 PDF 文件名预览、表格错列数值、TB 区室 rank、面板隐式边 ID 和非法注释坐标。
- 图表图例按系列类型显示色块、线或标记；`probe.json` 记录依赖版本和执行代码哈希。

## 2026-12-09：第二提交候选

- 增加 PDF 图页视觉审查、区室全局 rank 和内容感知高度。
- `set_style` 同步处理内联 CSS 与 presentation attributes，并检查最终像素和未触碰源元素。
- 数值证据同时匹配提交引用和完整来源上下文。

## 2026-12-09：首个提交候选

- 建立两阶段材料索引、Agent 中间表示、确定性 SVG、真实 PDF/PNG 导出和结果状态机。
- 支持 schematic/mechanism/process、chart 和保源 SVG edit。
- 实现逐元素来源定位、数据映射、导出检查、缺材料/结构阻断及合成最小示例。
