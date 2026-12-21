#!/usr/bin/env python3
"""Starter demo: prints the top-10 masters, universe, and rules."""
from strategies import MASTERS, RULES, UNIVERSE, growth_score


def main() -> None:
    print("美股量化交易系统：彼得·林奇成长股派")
    print("\n世界前 10 代表人物：")
    for i, name in enumerate(MASTERS, 1):
        print(f"{i:2d}. {name}")
    print("\n观察池：", ", ".join(UNIVERSE))
    print("\n量化规则：")
    for rule in RULES:
        print("-", rule)
    print("\n示例评分：", growth_score(trend=10, growth=8, liquidity=5, volatility=3))
    print("注意：这是研究与模拟交易代码，不会自动下单，不构成投资建议。")


if __name__ == "__main__":
    main()
