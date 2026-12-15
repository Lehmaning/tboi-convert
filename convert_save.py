#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Isaac Repentance+ 存档转换工具：SAVE10R → SAVE09R

用途：把 Repentance+ Release 的云存档（文件头 ISAACNGSAVE10R）转成
网站 tboi.online 能识别的格式（文件头 ISAACNGSAVE09R，11 节）。

存档二进制结构（逆向自 REPENTOGON SaveFile.h 和 tboi.online 的
pgd-pure-model.mjs）：
  - 文件头 16 字节：前 14 字节版本标识字符串，后 2 字节空格。
  - 数据按"节"存储，每节 = 节ID(4B LE) + 容量(4B LE) + 条目数(4B LE) + 条目数据。
  - 节 1..11：成就、击杀计数器、随机种子、物品、图鉴等。
  - 节 12（仅 SAVE10R）：Stages Visited，走过哪些关卡。网站解析器只认 11 节。
  - 文件尾：counter(4B) + checksum(4B)。

转换 = 删掉第 12 节 + 文件头改成 ISAACNGSAVE09R + 重算尾部校验和。

校验和算法（取自 pgd-pure-model.mjs / make_unlocked_save.mjs，已验证）：
  - 非标准 CRC-32：多项式 0xedb88320，种子 0xfedcba76，反射。
  - 覆盖范围：[0x10, len-4)，即从文件头后到校验和字段之前。
  - 查找表用"算术移位"生成（首轮逻辑移位，第 2..8 轮算术移位），
    与标准 zlib 反射表不同，必须按此实现，否则校验和会不匹配。

用法：
  python convert_save.py <输入.dat> [输出.dat] [--zip]
  --zip  额外打包成 tboi.online 可导入的 zip（含 isaac-saves.json）
"""

import struct
import sys
import os
import zipfile
import json
import datetime

# ---- 校验和常量（勿改） ----
POLY = 0xedb88320   # CRC-32 多项式
SEED = 0xfedcba76   # 自定义种子
HEADER_REP = b"ISAACNGSAVE09R  "  # 目标头（Repentance+ Beta / Repentance）
HEADER_REP10 = b"ISAACNGSAVE10R  "  # 源头（Repentance+ Release）

# 各节条目宽度（字节/条目）。节 11 是变长图鉴，单独处理。节 12 是 1 字节/条目。
SECTION_WIDTH = {1: 1, 2: 4, 3: 4, 4: 1, 5: 1, 6: 1, 7: 1, 8: 4, 9: 4, 10: 1, 12: 1}


def _as_i32(x):
    """把无符号 32 位转成有符号（用于算术右移）。"""
    x &= 0xFFFFFFFF
    return x if x < 0x80000000 else x - 0x100000000


def _crc_entry(idx):
    """生成 8 位查找表第 idx 项：首轮逻辑移位，第 2..8 轮算术移位。"""
    c = idx & 0xFF
    c = (c >> 1) ^ (POLY if (c & 1) else 0)
    for _ in range(1, 8):
        carry = c & 1
        c = (_as_i32(c) >> 1) & 0xFFFFFFFF
        if carry:
            c ^= POLY
        c &= 0xFFFFFFFF
    return c & 0xFFFFFFFF


_CRC_TABLE = [_crc_entry(i) for i in range(256)]


def checksum(data, start, end):
    """计算自定义 CRC-32，覆盖 data[start:end]，种子 SEED。"""
    reg = (~SEED) & 0xFFFFFFFF
    for b in data[start:end]:
        reg = ((reg >> 8) ^ _CRC_TABLE[(reg ^ b) & 0xFF]) & 0xFFFFFFFF
    return (~reg) & 0xFFFFFFFF


def parse_sections(data):
    """解析存档的所有节，返回 [(节ID, 起始偏移, 结束偏移), ...]。"""
    n = len(data)
    secs = []
    off = 20  # 跳过 16 字节头 + 4 字节未知字段
    while off + 12 <= n - 4:
        sid, cap, cnt = struct.unpack_from("<III", data, off)
        if sid < 1 or sid > 12:
            break
        if sid == 11:
            # 图鉴：4 个子节，每个子节 = 子节ID(4B) + 大小(4B) + 条目(大小/4 * 8B)
            p = off + 12
            for _ in range(4):
                ssz = struct.unpack_from("<I", data, p + 4)[0]
                p += 8 + (ssz // 4) * 8
            secs.append((sid, off, p))
            off = p
        else:
            w = SECTION_WIDTH.get(sid, 1)
            end = off + 12 + cnt * w
            secs.append((sid, off, end))
            off = end
    return secs


def convert_10_to_09(src_path, dst_path=None, make_zip=False):
    """把 SAVE10R 存档转成 SAVE09R。返回 (转换后字节, 输出路径列表)。"""
    data = open(src_path, "rb").read()
    if not data[:16].startswith(b"ISAACNGSAVE"):
        raise ValueError(f"不是有效的 Isaac 存档（头：{data[:16]!r}）")

    secs = parse_sections(data)
    sids = [s[0] for s in secs]

    # 去掉第 12 节（Stages Visited）。SAVE09R 没有它；若输入已是 09，就无需删。
    new_data = bytearray(data)
    if 12 in sids:
        s12 = [s for s in secs if s[0] == 12][0]
        new_data = bytearray(data[:s12[1]] + data[s12[2]:])
        removed = "已删除第 12 节（Stages Visited）@偏移 %d-%d" % (s12[1], s12[2])
    else:
        removed = "输入存档没有第 12 节，无需删除"

    # 文件头改成 SAVE09R
    new_data[0:16] = HEADER_REP

    # 重算尾部校验和
    blen = len(new_data)
    cs = checksum(bytes(new_data), 0x10, blen - 4)
    struct.pack_into("<I", new_data, blen - 4, cs)

    # 验证
    calc = checksum(bytes(new_data), 0x10, blen - 4)
    stored = struct.unpack_from("<I", new_data, blen - 4)[0]
    if calc != stored:
        raise ValueError("校验和验证失败")

    outputs = []
    if dst_path:
        open(dst_path, "wb").write(new_data)
        outputs.append(dst_path)

    if make_zip:
        zpath = (dst_path or os.path.splitext(src_path)[0]) + ".zip"
        savedir = "documents/my games/binding of isaac repentance+"
        manifest = {
            "format": "isaac-recomp-saves/1",
            "exported": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
            "slot": 1,
            "files": [{
                "key": "c:/isaac/" + savedir + "/persistentgamedata1.dat",
                "src": "",
                "name": savedir + "/persistentgamedata1.dat",
            }],
        }
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(savedir + "/persistentgamedata1.dat", bytes(new_data))
            zf.writestr("isaac-saves.json", json.dumps(manifest, indent=1))
        outputs.append(zpath)

    return bytes(new_data), outputs, removed


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else None
    make_zip = "--zip" in sys.argv

    if not os.path.exists(src):
        print(f"错误：找不到输入文件 {src}", file=sys.stderr)
        sys.exit(1)

    result, outputs, removed = convert_10_to_09(src, dst, make_zip)
    header = result[:16].decode()
    print(f"输入：{src}")
    print(f"输出头：{header}")
    print(f"转换后大小：{len(result)} 字节")
    print(f"操作：{removed}")
    print(f"校验和：0x{struct.unpack_from('<I', result, len(result)-4)[0]:08x}（已验证）")
    for p in outputs:
        print(f"已写出：{p}（{os.path.getsize(p)} 字节）")


if __name__ == "__main__":
    main()
