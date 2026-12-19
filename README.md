# yf-eda

面向嘉立创 EDA 专业版的原理图 Skill。按信号阅读顺序绘制，按真实脚号复核，按页和图元定位差异。适合接手已有原理图、复绘接口或电源模块、检查多页工程。

**当前版本　v1.0.0-rc.4 · 预发布**　[下载预发布包](https://github.com/huaian1124/yf-eda/releases/tag/v1.0.0-rc.4)　·　[技能入口](yf-eda/SKILL.md)　·　[验收与限制](docs/validation.md)

## 一分钟跑通离线示例

需要 Python 3.11 或更高版本。以下命令在仓库根目录执行，只需标准库，不启动编辑器。Windows 下可以把 `python` 换成 `py -3`。

```sh
python -B -X utf8 yf-eda/scripts/identity.py examples/demo.epru --page examples/page1.json examples/demo.enet --page examples/page2.json examples/demo.enet --pins examples/pins.json
python -B -X utf8 yf-eda/scripts/moli_review.py examples/grid.json --grid
python -B -X utf8 tests/test_release.py
```

第一条模拟 U1 的两个分部。两页恰好都使用图元 ID `x`，必须带页号查找。源文件内第二页在前，报告根据实际页序排序。

| 图页 | 图元 | 分部 | 端点 | 物理位号 |
|---|---|---|---|---|
| P1 | x | A | U1.1 | U1 |
| P2 | x | B | U1.2 | U1 |

预期在 `identity` 中看到 2 页、2 个实例、1 个物理位号和 2 个端点。第二条会给出两种同样符合记录的网格步长。工具保留“未确认”，不会替你更改设置。

示例为最小合成数据，只测试解析与关联逻辑，不能作为实际电路或完整 EDA 工程打开。

## 安装到 Codex

在需要使用的项目内，将仓库中的 [yf-eda](yf-eda) 整个目录放到 `.agents/skills/yf-eda/`。也可把 Release 中的 Skill ZIP 解压到项目的 `.agents/skills/`。确认入口为 `.agents/skills/yf-eda/SKILL.md`，保留 scripts、references 和 agents。目录已有自定义修改时请先备份。开启新会话后用 `$yf-eda` 调用。

> 用 $yf-eda 只读核对这份三页工程。按页列出位号、分部和 UID，把同名网络与实际网表端点分开，保留所有锁定，不要改图。

> 用 $yf-eda 对照原稿复绘 microSD 接口。在新副本里保留每个排阻通道、屏蔽端、未装件和串阻两侧网名。交付逐脚表、差异摘要及重开证据。

## 能力与入口

| 任务 | 工具 | 输出 |
|---|---|---|
| 多页盘点 | [moli_inventory.py](yf-eda/scripts/moli_inventory.py) | .eprj3 文件夹工程、原生 ZIP、单流 .epro2 或 .epru 的页序、位号与分部候选 |
| 跨页身份复核 | [identity.py](yf-eda/scripts/identity.py) | 原图、逐页回读和整卷 ENET 的器件、分部、引脚与身份差异 |
| 只读图面检查 | [moli_review.py](yf-eda/scripts/moli_review.py) | 端口名、符号出线、分隔线净距及按对象比较的规则记录 |
| 已有图纸预演 | [preview.py](yf-eda/scripts/preview.py) | 依据已登记快照和库证据提出局部变更，歧义保留 |
| 新工程复绘 | [总线绘制](yf-eda/references/总线布局与复验.md) · [电源模板](yf-eda/references/电源绘图.md) | 限已验证的结构和明确的端点表。独立种子、原生绘制、保存与重开 |
| 接口对照 | [多芯片](yf-eda/references/多芯片布局.md) · [跨板验收](yf-eda/references/跨板验收.md) | 逐脚核对、同功能行对比、读图路径和原稿来源 |

## 使用边界

- 先用可信的本地副本。只读审阅不需要登录或连接编辑器。原生绘图需可用的 Windows 版嘉立创专业版、`lceda-pro` 及系统库。历史验证使用 4.1.128，其他版本需先核实接口与图幅。
- 打印与部分原稿提取功能另需 PyMuPDF、Playwright 和本机 Chrome。公开仓库不附带客户端、私人快照、库缓存和参考板完整原生工程。配套工程命令中的文件和目录由使用方提供。
- 不自动合并 UID、不重编位号、不修改全局网格或降低 DRC 条件。保留未执行、未确认和风险项。模板复绘不能替代整板电气审核、选型、PCB 或投产验收。
- 旧版归档保留原品牌签名，新增输出使用 yf-eda。见 [变更说明](CHANGELOG.md) 和 [来源及许可](yf-eda/NOTICE.md)。
