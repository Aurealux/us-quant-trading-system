# us-quant-trading-system

Automated US stock quantitative trading system with risk management and portfolio monitoring.

## 美股量化交易系统：彼得·林奇成长股派

流派：成长股 / GARP

## 世界前 10 代表人物

1. 彼得·林奇
2. 菲利普·费雪
3. 托马斯·罗·普莱斯
4. 威廉·欧奈尔
5. 约翰·聂夫
6. 谢尔比·戴维斯
7. 查克·阿克里
8. 特里·史密斯
9. 尼克·特雷恩
10. 弗朗索瓦·罗雄

## 观察池

NVDA, MSFT, AMZN, META, GOOGL, AVGO, COST, LLY, V, MA

## 量化规则

- 盈利持续增长
- PEG 不过高
- 负债可控
- 买自己能理解的公司
- 组合分散，定期复盘

## 运行

```bash
python3 main.py
```

## 说明

- 这是公开的研究与模拟交易入门代码。
- 不包含真实账户密钥，不会自动下单。
- 先回测和模拟交易，再考虑实盘。
- 不构成投资建议。


## 当前行情模拟交易

GitHub Actions 每 15 分钟运行一次 `paper_trader.py`，只抓当前行情，不下载历史行情。
模拟账户数据保存在本仓库的 `state.json` 和 `paper_log.csv`。
这是模拟交易，不会真实下单。

## 自动下单模块（默认关闭、默认模拟）

`auto_order.py` 是自动下单软件模块，提供统一订单接口和券商/交易所适配层占位
（美股 Alpaca/IBKR、外汇 OANDA、加密 Binance/CCXT 风格）。

- **默认绝不真实下单**：`LIVE_TRADING` 环境变量默认 `false`，模拟模式只打印模拟成交。
- 即使设置 `LIVE_TRADING=true`，本版本适配层未实现真实发单，会直接拒绝；实盘接入必须人工审查代码后再单独开发确认。
- **API Key 只放环境变量**（如 `ALPACA_API_KEY`、`OANDA_API_TOKEN`、`BINANCE_API_KEY`），绝不写进代码或提交到仓库。
- 风控开关（环境变量）：`MAX_ORDER_USD` 单笔限额（默认 100）、`DAILY_LOSS_LIMIT_USD` 日亏损限额（默认 50）、`STOP_LOSS_PCT` 止损百分比（默认 8）、`EMERGENCY_STOP=true` 或创建 `kill_switch.txt` 紧急停止一切下单。
- 与 `paper_trader.py` 的关系：模拟盘照常每 15 分钟运行，本模块不改动它、也不会被自动调用；将来策略信号可经 `signal_to_order()` 转成统一订单先过风控。
- 模拟演示：`python3 auto_order.py --side buy --notional 50 --price 100`
- 风险提示：自动下单可能快速亏损，实盘前必须先长期模拟验证、设好限额与止损，并确认券商/交易所规则与当地法规。不构成投资建议。
