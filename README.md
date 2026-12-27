# 慢慢变富 · A 股红利策略 V5

从 [V5 正式规则](Dividend_V5.md) 开始。当前采用方案 C，每日收盘检查股息率，只有股息率低于 3% 单独触发卖出时才额外尝试补位。扣非同比下降触发的卖出留待 5 月、9 月或 11 月统一买入。

日常复核可双击 [启动V5持仓助手.cmd](启动V5持仓助手.cmd)。[使用说明](V5持仓助手使用说明.md) 包含持仓导入、收盘更新、登记成交和导出计划的操作步骤。个人账户只保存在本机。

## 查阅当前回测

| 资料 | 用途 |
|---|---|
| [五年买卖时机报告](V5_tests/timing_v2/五年买卖时机.html) | 下载后用浏览器打开，查看同一持仓起步、空仓起步与不同成交假设的结果 |
| [全组汇总](V5_tests/timing_v2/全组汇总.csv) | 对比六种买入方式和两种卖出检查时机 |
| [逐笔交易](V5_tests/timing_v2/逐笔交易.csv) · [卖后等待](V5_tests/timing_v2/卖后等待.csv) | 核对卖出原因、交易日期与下次买入间隔 |
| [选股记录](V5_tests/timing_v2/选股记录.csv) · [订单执行](V5_tests/timing_v2/订单执行.csv) · [每日账户](V5_tests/timing_v2/每日账户.csv) | 复核选股计划、成交和资金变化 |

当前方案在汇总中对应「扩展预案 / 基准 / 每日 / 仅低息补位」。各方案从相同持仓出发的五年比较请选择「最近五年同仓」，明细表选「起点＝同仓」。历史模拟不能保证未来表现。

## 本地复核

本项目使用 Git LFS 保存两份行情数据。安装 Git LFS 后克隆仓库，在根目录运行以下命令。复算会重写 `V5_tests/timing_v2` 下的研究输出。

```sh
git lfs pull
python -X utf8 V5_tests/timing_v2/replay.py
python -X utf8 V5_tests/timing_v2/report.py
```

复算使用 Python、NumPy 和 pandas。保留根目录中的原始 ZIP、`V5_tests` 内的信号文件及目录结构。历史数据来源与覆盖限制见[原回测说明](V5_tests/README.md)。

## 历史资料

根目录中以 `V5_2016-2026` 开头的文件、早期研究报告及压缩包保留生成时的规则。原版正式文件可在 [Git 历史](https://github.com/zhaozhe-ustc/manman-bianfu/commits/main/Dividend_V5.md) 中查阅。当前执行规则以 [Dividend_V5.md](Dividend_V5.md) 为准。
