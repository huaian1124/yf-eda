# microSD 跨板绘制

原稿以卡座侧为边界，核清 CLK、CMD、DAT0–3、CD 的引脚、网名、方向、支路与供电。接口页外的主控、供电开关和电源滤波不在本模板内。示例为 [BeagleBone Black](Black.json)、[AI-64](AI64.json)、[BeaglePlay](Play.json)。原理图裁片、逐脚证据与核对脚本在完整成果包。

## 输入

- topology 取 microsd。parts 按位号给出库料号 code、检索名 query、显示名 caption 和装配标记 fit。pins 按“位号.脚号”给网络。匿名网用 $ 前缀且每组唯一。roles 将逻辑触点号映射到实际库脚。ground 与 supply 分别指定卡座的信号地和供电。
- 检测脚有两种定义。C961682 的 9 接地，10 引出 CD，11–14 对应 S1–S4。库内 CLX 按原图显示 CLK。C9900081624 的 9 引出 CD，G1–G4 对应原图 10–13。更换库件前先逐脚核对实际符号与焊盘，同样脚数可能只有一只开关端子及五只金属外壳脚。
- 本页约定时钟输入、命令与数据双向、检测输出。跨页端口名保持原文。在页内截断信号时明确说明边界和方向约定。
- 各主干最多一只串阻、一只上拉和一只对地支路。引出网、卡端网及上拉电源分别匹配。禁止合并只差后缀的供电网络。保留未装电容、数字地与机壳地的区别。按实测端点旋转器件，上拉、保护与对地电容从本行就近引出。
- 先用七行的统一阅读顺序比较信号，再核对右侧供电、屏蔽和旁路。卡检测经折返或开关时，沿原图结点逐段检查。不能只按行高猜测。独立测量引脚集合、导线交叉、文字遮挡、端口方向、装配状态与规则警告。

## 复现

按 [总线绘制流程](总线布局与复验.md) 运行 seed.py、draw_bus.py、audit_bus.py、print_bus.py。使用同一套已放置种子时可跳过 seed.py。A、B、C 分别调整行距、分组间距与卡座列位。比较不同电路时固定同一种模式，以免误把布局变化当作电气变化。不得跨板比较总分。重新绘图必须使用未占用目录。

以下命令在配套工程工作目录执行。输出目录需不存在。输入按回读目录和原稿裁片成对提供，脚本会生成交互审图页、逐脚核对表、原生副本、A3 图册和逐行差异表。仅对可信本地输入执行。

```powershell
python -B -X utf8 .agents/skills/yf-eda/scripts/card_review.py 新审图 结果/Black-A 原稿核对/Black.png 结果/AI64-A 原稿核对/AI64.png 结果/Play-A 原稿核对/Play.png
```

## 验收边界

trace_warnings 区分同名跨页端口与卡检测的独立上拉供电。后者只在网表上确为单脚、图面命中同名电源标记、端子确为对应上拉的电源端时单列。其他悬空仍报错。标记来源不等于电气通过。替代符号、参考位号映射、局部网名与外部连接须单列。

来源为 BeagleBoard.org、Seeed Technology 等的 [BeagleBone Black D1 第 11 页](https://github.com/beagleboard/beaglebone-black/blob/master/BBB-SCH.pdf)、[BeagleBone AI-64 B1 第 20 页](https://github.com/beagleboard/beaglebone-ai-64/blob/main/hw/BeagleBone_AI-64_Rev_B1_SCH_220602.pdf)、[BeaglePlay v1.0 第 9 页](https://github.com/beagleboard/beagleplay)。本项目节选、重排和中文标注。AI-64、BeaglePlay 参考工程见各仓库 [AI-64 许可](https://github.com/beagleboard/beaglebone-ai-64/blob/main/LICENSE)、[BeaglePlay 许可](https://github.com/beagleboard/beagleplay/blob/main/LICENSE)。
