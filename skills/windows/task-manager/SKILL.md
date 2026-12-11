---
name: windows-task-manager
description: 在 Windows 10/11 中打开任务管理器、结束进程、确认进程状态。
version: 1
priority: 80
risk: low
os: [windows]
apps: ["任务管理器", "Task Manager", "Taskmgr"]
triggers:
  goal_keywords: [任务管理器, 任务管理, 结束进程, 结束任务, 进程, task manager, taskmgr]
  goal_patterns: ["(结束|关闭|杀掉).*(进程|任务)"]
  screen_keywords: [任务管理器, Task Manager, 进程]
  exclude_keywords: [手机, Android, 关闭任务管理器, 退出任务管理器]
last_verified: 2026-12-11
---

## 推荐做法：打开任务管理器

1. 直接按 `Ctrl + Shift + Esc`。这是 Windows 10/11 的全局快捷键，一步打开。
2. 如果屏幕上已经有任务管理器窗口，不要重复打开，直接在窗口里操作。

## 备选做法（仅当快捷键无效时）

- `Ctrl + Alt + Delete` → “任务管理器”；或 `Win + R` → `taskmgr` → 回车。

## 过时 / 不推荐

- 不要默认用 `Win + R` → `taskmgr` 中转：多一个“运行”对话框步骤，输入焦点容易丢。
- 如果已经打开了“运行”对话框，就直接输入 `taskmgr` 回车，不要中途换路径。

## 结束进程

1. 确认当前在“进程”页签。
2. 在列表中找到目标应用；列表较长时先滚动或按名称排序。
3. 右键目标 → “结束任务”。
4. 如出现确认弹窗，点击“结束进程”。

## 成功判据

- 打开成功：屏幕上有标题为“任务管理器”的窗口，能看到“进程 / 性能”等页签。
- 结束成功：目标进程从列表消失，对应应用窗口关闭。

## 常见坑

- 任务管理器可能以精简模式打开；点击“更多详细信息”展开“进程”页签。
- 中文系统是“结束任务”，英文系统是“End task”。
- 不要误点“结束进程树”，除非任务要求结束子进程。
