---
title: 示例：PowerShell 5.1 串联命令要用分号
summary: Windows PowerShell 5.1 不支持 && 和 ||，多条命令用分号分隔，并用 $LASTEXITCODE 或 $? 判断上一步是否成功
type: 踩坑
status: 在用
questions:
  - PowerShell 里用 && 报错 The token '&&' is not a valid statement separator
  - Windows 终端里怎么串联多条命令
  - 为什么同一条命令在 bash 能跑，在 PowerShell 报错
keywords: [PowerShell, "&&", 分号, LASTEXITCODE, Windows, 命令串联]
sources: []
---

> 框架示例：内容为脱敏示意，用来展示一张标准“踩坑”知识卡的写法。

## 结论 / 做法

1. Windows PowerShell 5.1 用 `;` 串联命令，不用 `&&` / `||`。
2. 需要“上一步成功才继续”时，显式判断：`cmd1; if ($LASTEXITCODE -eq 0) { cmd2 }`。
3. 退出码为 0 也不等于成功，关键命令看输出。

## 适用和不适用

- 适用：Windows PowerShell 5.1（Windows 自带版本）。
- 不适用：PowerShell 7+（pwsh）已支持 `&&` / `||`；Git Bash、zsh、bash 照常用 `&&`。

## 踩过的坑（症状 → 原因 → 解法）

- **症状**：`The token '&&' is not a valid statement separator in this version.`
- **原因**：5.1 的语法不支持管道链运算符。
- **解法**：改为 `;` 加 `$LASTEXITCODE` 判断；复杂命令落成 `.ps1` 文件再运行。

## 依据

- 实测（示例：在 Windows PowerShell 5.1 上复现并验证解法）。
