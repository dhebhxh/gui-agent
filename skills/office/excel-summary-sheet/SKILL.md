---
name: excel-summary-sheet
description: 在 Excel 中新建汇总工作表，并用 SUM 计算列合计。
version: 1
priority: 60
risk: low
os: [windows]
apps: ["Excel", "工作簿"]
triggers:
  goal_keywords: [Excel, 汇总, 合计, 求和, SUM, 收入, 支出, 货币]
  goal_patterns: ["(新建|创建).*(工作表|汇总表)", "(计算|求).*(总额|合计|总和)"]
  screen_keywords: [Summary, Total Revenue, 汇总, 合计]
last_verified: 2026-12-11
---

## 适用范围

Excel 2019 / 2021 / Microsoft 365。用于新建汇总工作表、计算列合计并设置货币格式。

## 推荐做法

1. 按 `Shift + F11` 新建工作表（或点击底部 `+`）。
2. 双击新表标签，输入 `Summary`，按回车。
3. 点击 A1，输入 `Total Revenue`，按 Tab 到 B1，输入 `Total Expenses`。
4. A2 输入 `=SUM(原表名!A2:A100)`，B2 同理；先确认原表名和实际数据范围。
5. 选中 A2:B2，开始 → 数字格式 → 货币。

## 成功判据

- 底部出现 `Summary` 标签；A1/B1 文本正确；A2/B2 显示数值且为货币格式。

## 常见坑

- 原表名含空格时，公式要加单引号：`='Raw Data'!A2:A100`。
- 输入公式前确认单元格处于编辑状态，否则可能把公式当文本。
- 不要手动逐行相加；优先用 SUM。
- 如果 `Shift + F11` 被其他软件占用，改用底部 `+` 新建。
