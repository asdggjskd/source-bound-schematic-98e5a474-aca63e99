# Source-bound scientific schematic Skill

从实际科研材料生成或编辑可追溯的 SVG，并由同一最终 SVG 导出 PDF 和 PNG；合同或任务明确要求时可增加 EPS、RGB/CMYK TIFF 与通用出版参数预检。语义判断由调用 Agent 完成；脚本负责材料索引、证据回查、确定性布局、数据映射、保源编辑、导出与状态判定。运行期不调用外部 API。

## 调用

每次只处理一个案例，可从任意当前目录调用：

```bash
python3 /skills/weekly-skill/run.py --case /input/case.json --task /input/task.md --out /app/output --prepare
python3 /skills/weekly-skill/run.py --case /input/case.json --task /input/task.md --out /app/output --graph /app/work/graph.json
```

第一阶段写 `materials.json`、`probe.json` 和中间状态 `result.json`。Agent 阅读原始文件及材料索引后，按 `schema/graph.schema.json` 建立 `graph.json`。第二阶段重读原案例契约，不依赖当前目录或第一阶段缓存。`--task` 可显式指定任务文件。不带 `--graph` 时仅接受案例内嵌中间表示、`/app/work/graph.json` 或保守的逐字关系短语；自动短语结果仍需科学复核。

## 中间表示

- `schematic / mechanism / process`：`nodes + edges + zones`。节点有稳定 ID、原始标签、类型与证据；边明确 `src/dst/kind/direction`。机制图可指定区室、层级和位置；流程图保留分支、反馈和时序。`panels[]` 支持独立子图及跨面板关系，panel 内保留 nodes/edges/zones/annotations，顶层 edges 可连接不同 panel 的节点。
- `chart`：`chart + series + rows`，或 `panels[]` 多面板。每行保留 `x/y/err/n` 与逐字段来源。柱、线、散点、误差线、图例、坐标轴和 `data_map.json` 共用同一份数据。缺失值不置零，不自动插值、换算或统计；数值 x 折线按 x 升序连接并在缺失处断开，分类折线保留类别顺序。自动配色超过 8 个系列时确定性扩展而不循环复用，`layout.columns` 可指定面板列数。
- `edit`：`edit.source_svg + operations`。操作按元素 ID 执行 `set_text / set_attribute / set_style / move / remove`；原输入不改写，未触及的 ID、图层、defs、样式和文本保留。`set_style` 同步更新内联 CSS 与 presentation attribute，避免被原有 `style` 覆盖；每次操作记录前后值、后置条件及源文件哈希。

`contract_values` 仅用于标准结果骨架未覆盖的 organizer 自定义字段，值必须来自真实结果。不得借该字段绕过证据或状态校验。

## 输出

标准文件名为 `figure.svg`、`figure.pdf`、`figure.png`；契约中的 `const`/`filename` 或 `graph.filenames` 可指定其他安全 basename。另交付：

- `brief.json`：实际画布、语言、导出参数和输入哈希；
- `graph.json`、`entities.json`、`relations.json`：可复绘中间表示；
- `data_map.json`：图元到面板、系列、源行和证据的映射；
- `materials.json`：页/段文本、原始表格单元格、图片登记、可编辑源及解析异常；
- `probe.json`：实际 Python 库及版本、外部命令、选中字体和本次执行代码的聚合 SHA-256；
- `visual_review.json`：Agent 实际查看源图页或图片后的来源、页码、区域和观察记录；未查看时为空，不自动充当科学证据；
- `export_report.json`：请求格式、实际产物、渲染器降级记录、DPI/色彩、字体/线宽/画布测量和预设检查；明确请求时另有 `figure.eps`、`figure.tiff`；
- `result.json`：标准骨架、原始 `output_contract` 全部根字段、逐元素证据、验证、修改记录、不确定性和缺失信息。

## PDF 源图视觉复核

`materials.json` 为 PDF 登记每页文本字符数，并在准备阶段将相关图页渲染到 `/app/work/source-pages/`（本地验证时使用输出目录旁的 `work/`）。页选择优先匹配任务指定的 Figure/Fig./图编号及相邻页，再覆盖其他图页，单个 PDF 最多 12 页。实际路径和图像哈希记录在 `files[].rendered_pages`；多页时另生成带页码的 `files[].contact_sheet`，仅供一次查看定位，不能代替全分辨率源页。文本提取不能恢复图中箭头、区室、分支和反馈，Agent 必须打开这些页面，再按需查看目标 panel 的局部放大图。目标页未自动生成时可手动执行：

```bash
pdftoppm -f N -l N -singlefile -r 200 -png SOURCE.pdf /app/work/source-page-N
```

caption 用于定位和交叉核对，不能代替源图。实际查看后在 `graph.visual_review[]` 记录来源、页码、区域与观察；该记录只补充审计，不替代文字或表格证据。图表数值优先使用实际源数据，像素估读仅在任务明确要求数字化时使用，并须标记近似值和不确定性。

## 导出适配与出版参数

默认请求为 `svg/pdf/png`。在 `graph.export` 中显式加入 `eps` 或 `tiff` 才生成对应文件；合同的 `const`/`filename` 和 `graph.filenames` 中的 EPS/TIFF basename 也会触发导出。EPS 由 CairoSVG 或 `rsvg-convert` 生成，并检查 PostScript 文件头与 BoundingBox；TIFF 由最终 PNG 经 Pillow 转为 LZW 压缩 RGB/CMYK，并回读验证尺寸、DPI 和色彩模式。

`templates/journal_presets.json` 提供 `rgb-300dpi`、`single-column-85mm`、`double-column-180mm` 和 `cmyk-tiff-300dpi` 通用预设。它们是可编辑的预检阈值，不代表任何特定期刊的官方规范。选择 `journal_preset` 后，检查 SVG 实际最小字号、最小线宽、画布毫米宽度和栅格 DPI；目标宽度不符给出警告，最小字号/线宽不符在默认 `enforce_preset=true` 时判为不完整。CMYK 转换仅作用于 TIFF，其他格式仍按 RGB 工作流报告，避免虚构色彩空间合规。

## 证据与状态

PDF/文本引用按来源文件和页或段回查；表格引用按文件、物理行、列和原始单元格回查。匹配仅做 Unicode 兼容归一化与空白折叠，不使用相似度、全文通配或缺行整列搜索。原始单元格引用必须完整保留，不能用子串截断改变数值。显示标签必须在自己的引用中出现，数值必须与完整来源上下文中的数值一致。同名文件必须用可区分的相对或绝对路径隔离。

`parse.status` 只描述输入解析；`case_status` 只描述任务完成。缺少必需输入或结构无法解析时为 `blocked`；证据、布局或导出未通过时为 `incomplete`；运行异常为 `failed`。只有结构、证据、SVG、PDF/PNG、布局和必填契约字段均通过时才为 `complete`。

## 依赖与降级

核心解析和 SVG 生成使用 Python 标准库；Pillow 用于真实字体量宽、联系表、PNG/TIFF 检查与转换。PDF 文本优先由 `pdftotext` 提取，缺省时尝试 PyMuPDF。PDF 导出依次尝试 CairoSVG、`rsvg-convert`、LibreOffice、PyMuPDF；PNG 可由 CairoSVG、`pdftoppm` 或 PyMuPDF 生成；EPS 尝试 CairoSVG/`rsvg-convert`。字体由 `fc-list` 和常见系统路径发现，缺字体时记录替代。没有渲染器时保留可编辑 SVG 和失败检查，不伪造任何导出件。实际版本和命令路径见每次运行的 `probe.json`。

## 最小示例

`examples/` 内的名称、材料和数值全部为**虚构示例**，不是正式案例或预生成答案。`concept`、`chart`、`edit` 和 `panels` 分别演示关系图、源数据图、保源编辑和多面板机制图。每个子目录包含输入、中间表示和调用说明；正式使用时必须重新读取实际材料并生成新的中间表示。

安装后可现场运行全部合成示例：

```bash
python3 /skills/weekly-skill/self_check.py --out /app/work/self-check
```

脚本逐个调用真实 `run.py`，检查 `case_status=complete`、失败项和导出件，输出 `self-check.json`；不联网，也不包含正式测试结果。

## 维护与复用

`templates/style.json` 集中维护关系色、节点色、图例色板和默认画布；`templates/journal_presets.json` 维护导出阈值；`schema/` 固定中间表示与结果结构；`CHANGELOG.md` 记录实际技术变更。修改布局、证据或导出代码后，应增加一个能区分修复前后行为的最小输入，并运行 `self_check.py`。缺陷报告需包含脱敏后的 `case.json`、源材料、`graph.json`、`probe.json` 和 `result.json`，不得只提交截图。运行期无网络依赖，版本与降级证据以实际 `probe.json`、`export_report.json` 为准。

## 边界

本 Skill 不选择统计方法、不补造缺失科研内容、不将艺术插画替代机制图，也不保证任意复杂拓扑自动达到出版级布局。布局或科学含义存在疑问时应保留不确定性并由研究者确认；不能以格式检查通过代替科学审查。
