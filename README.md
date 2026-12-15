# tboi-convert

把《以撒的结合：忏悔+》(Repentance+) 的 Steam 云存档（SAVE10R 文件头）转换成 tboi.online 能导入的 SAVE09R 存档。

## 背景

tboi.online 网站读取存档时只解析前 11 个节（section），遇到第 12 节 `Stages Visited` 会读取失败或进度丢失。本工具把 SAVE10R 存档转换成 SAVE09R：保留前 11 节所有进度，仅删除第 12 节，并重算校验和。

## 用法

```bash
python convert_save.py <输入存档.dat> <输出存档.dat> [--zip]
```

- `<输入存档.dat>`：SAVE10R 存档，例如 `rep+persistentgamedata1.dat`
- `<输出存档.dat>`：转换后的 SAVE09R 存档
- `--zip`：额外打包成 tboi.online 能导入的 zip（含 `isaac-saves.json`，与网站导出格式一致）

示例：

```bash
python convert_save.py rep+persistentgamedata1.dat converted.dat --zip
```

## 给 AI Agent 安装使用

Agent（Claude Code、OpenCode 等）可以用 `curl` 下载单文件脚本，无需 git 克隆：

```bash
# 下载到当前目录
curl -fsSL -o convert_save.py https://raw.githubusercontent.com/Lehmaning/tboi-convert/main/convert_save.py

# 直接运行（不落盘，适合一次性转换）
python <(curl -fsSL https://raw.githubusercontent.com/Lehmaning/tboi-convert/main/convert_save.py) <输入存档.dat> <输出存档.dat> --zip
```

脚本是纯 Python 标准库，任何环境有 `python3` 即可运行。

## 原理

存档结构：16 字节文件头（版本串，如 `ISAACNGSAVE10R`）+ 若干节（节 ID + 容量 + 条目数 + 数据）。校验和是非标准 CRC-32（poly `0xedb88320`、seed `0xfedcba76`），覆盖 `[0x10, 长度-4)`，不匹配则游戏视为损坏数据。

转换三步：

1. 解析节结构，删除第 12 节 `Stages Visited`
2. 把文件头从 `ISAACNGSAVE10R` 改成 `ISAACNGSAVE09R`
3. 重算校验和并写入

若输入存档没有第 12 节（已是 SAVE09R），脚本只改文件头并重算校验和。

## 依赖

纯 Python 标准库，无第三方依赖。
