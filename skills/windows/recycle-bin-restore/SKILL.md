---
name: windows-recycle-bin-restore
description: 从 Windows 回收站恢复误删的文件或文件夹。
version: 1
priority: 60
risk: low
os: [windows]
apps: ["回收站", "Recycle Bin"]
triggers:
  goal_keywords: [恢复文件, 还原文件, 恢复文件夹, recycle bin, restore]
  goal_patterns: ["(恢复|还原).*(文件|文件夹|项目)"]
  screen_keywords: [还原, Restore]
last_verified: 2026-12-11
---

## 适用范围

Windows 10 / Windows 11。用于把误删到回收站的文件或文件夹恢复到原位置。

## 推荐做法

1. 双击桌面上的“回收站”图标；如果桌面上没有，打开文件资源管理器，在地址栏输入 `shell:RecycleBinFolder` 回车。
2. 在列表中找到目标任务文件或文件夹，单击选中。
3. 右键 → “还原”；或点击工具栏的“还原选定的项目”。
4. 打开原目录，确认文件已经回到原位。

## 备选做法

- 如果回收站为空，说明文件已被永久删除或清空，本方法无法恢复；不要反复清空或刷新。

## 成功判据

- 目标文件从回收站列表消失，并出现在原目录中。

## 常见坑

- 不要点“清空回收站”。
- 如果选中了多个项目，右键“还原”会全部还原；先确认只选中目标。
- 中文系统是“还原”，英文系统是“Restore”。
