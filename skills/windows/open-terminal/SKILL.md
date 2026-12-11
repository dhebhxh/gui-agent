---
name: windows-open-terminal
description: 在 Windows 中点击“开始”并搜索打开终端，用于执行 code、ssh-keygen 等命令。
version: 1
priority: 85
risk: low
os: [windows]
apps: ["终端", "Terminal", "PowerShell", "命令提示符"]
triggers:
  goal_keywords: [终端, 命令行, 控制台, 命令提示符, terminal, cmd, powershell, shell, ssh-keygen, "code 命令"]
  goal_patterns: ["(打开|启动|进入|调出|使用|用).*(终端|命令行|控制台)", "(终端|命令行|控制台).*(执行|运行|输入|敲|生成|安装)"]
  screen_keywords: [终端, Terminal, PowerShell, 命令提示符]
  exclude_keywords: [关闭终端, 退出终端, 结束终端]
last_verified: 2026-12-11
---

## 推荐做法

1. 点击任务栏上的“开始”按钮（Windows 徽标）。
2. 开始菜单弹出后直接在搜索框输入 `终端`。
3. 按回车。
4. 若停在搜索结果页或窗口没出现，点击结果中的“终端”（英文系统 Terminal）。
5. 点一下终端窗口内部聚焦，输入命令后回车。

常用命令：`code` 打开 VS Code；`ssh-keygen -t ed25519` 生成默认路径、无密码密钥，后 3 个提示直接回车。

## 备选做法

- `Win + X` → “终端”，或右键“开始”按钮 → “终端”。

## 过时 / 不推荐

- 不要用 `Win + R` → `cmd` 中转：打开的是旧控制台，不是终端。
- 不要选“终端预览”，除非任务要求预览版。

## 成功判据

- 屏幕出现终端窗口，含 PowerShell 标签页和闪烁光标。
- `code` 拉起 VS Code；`ssh-keygen` 显示 `Your identification has been saved in ...`，`~/.ssh/` 出现 `id_ed25519` 和 `id_ed25519.pub`。

## 常见坑

- 中文系统搜“终端”，英文系统搜 Terminal；结果要等 1–2 秒，别连按回车。
- 输入没反应时先点终端窗口内部，确认焦点不在搜索框。
