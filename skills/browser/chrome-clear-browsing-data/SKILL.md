---
name: chrome-clear-browsing-data
description: 在 Chrome/Edge 中清除指定时间范围的浏览数据。
version: 1
priority: 70
risk: medium
os: [windows]
apps: ["Chrome", "Edge", "浏览器"]
triggers:
  goal_keywords: [清除浏览数据, 删除浏览数据, 清理缓存, clear browsing data]
  goal_patterns: ["(删除|清除|清理).*(浏览|历史|缓存).*(数据|记录)?"]
  screen_keywords: [清除浏览数据, Clear browsing data]
last_verified: 2026-12-11
---

## 适用范围

Chrome / Edge 桌面版。用于清除指定时间范围的浏览历史、缓存等数据。

## 推荐做法

1. 按 `Ctrl + Shift + Delete`，直接打开“清除浏览数据”对话框。
2. 时间范围选择任务要求的范围（例如“过去一小时”）。
3. 勾选任务要求的类别；只要求“浏览数据”时，默认勾选“浏览历史记录”。
4. 点击“清除数据”。

## 备选做法

- 右上角三点 → 更多工具 → 清除浏览数据。

## 过时 / 不推荐

- 不要先打开设置页再逐级找“隐私和安全”，快捷键可以一步到位。

## 成功判据

- 对话框关闭，页面提示“已清除浏览数据”；或“清除数据”按钮变为不可用。

## 常见坑

- 时间范围默认不是“过去一小时”，必须显式选择任务要求的范围。
- 不要误勾“密码”和“自动填充”，除非任务明确要求。
- 清除操作不可撤销；确认时间范围和类别后再点“清除数据”。
