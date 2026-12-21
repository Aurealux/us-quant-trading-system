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
