"""命令流解析器.

职责:把输入的一整段 OSIS 命令流文本解析成多条 ParsedCommand.
保留模块标记，不改变命令的原始顺序。

支持:
    - 行注释（//、#）
    - 多行续行（行末逗号 / 下一行首字符为空白+逗号）
    - 分号分隔的多条命令
    - 空行
    - *dim / 矩阵赋值（kind=matrix_dim / matrix_assign）
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterator, List

from .split import split_cmd, split_commands

# 矩阵赋值命令正则表达式
MATRIX_ASSIGN_RE = re.compile(r"^(\w+)\[([\d,\s]+)\]\s*=\s*(.+)$")
# 注释行正则表达式
COMMENT_LINE_RE = re.compile(r"^\s*(//|#)")
# 空白行正则表达式
BLANK_RE = re.compile(r"^\s*$")


# 已解析的 OSIS 命令
@dataclass
class ParsedCommand:
    """一条已解析的 OSIS 命令"""
    raw: str
    fields: List[str]
    name: str
    source: str = ""
    kind: str = "normal"  # normal | matrix_dim | matrix_assign
    matrix_name: str = ""
    matrix_indices: tuple[int, ...] = ()
    matrix_value: str = ""
    module: str | None = None


def _join_continuation_lines(lines: List[str]) -> List[str]:
    """处理一条命令拆成多行命令的情况"""
    result: List[str] = []
    buf = ""
    for raw_line in lines:
        if buf:
            buf += " " + raw_line.strip()
            if not buf.rstrip().endswith(","):
                result.append(buf.strip().rstrip(";"))
                buf = ""
        else:
            if raw_line.rstrip().endswith(","):
                buf = raw_line.rstrip()
            else:
                result.append(raw_line.strip().rstrip(";"))
    if buf:
        result.append(buf.strip().rstrip(";"))
    return result


# 去除一行内的 // 注释（保留 // 之前的有效命令部分）
def strip_inline_comment(line: str) -> str:
    if "//" not in line:
        return line
    pos = line.find("//")
    if pos == 0:
        return ""
    if line[pos - 1] in (" ", "\t"):
        return line[:pos].rstrip()
    return line


# 迭代"物理命令行":合并续行;不过滤注释/空行,留给调用方决定
def iter_physical_lines(text: str) -> Iterator[str]:
    """逐行 yield 物理命令行(已合并续行)。"""
    yield from _join_continuation_lines(text.splitlines())


# 创建已解析的命令
def _make_parsed_command(fields: List[str], source: str) -> ParsedCommand:
    first = fields[0] if fields else ""
    return ParsedCommand(
        raw=source,
        fields=fields,
        name=first,
        source=source,
        kind="normal",
    )


# 解析一条命令,返回已解析的命令列表
def _parse_one_command(source: str) -> List[ParsedCommand]:
    fields = split_cmd(source)
    first = fields[0] if fields else ""
    lower_first = first.lower()
    # 处理 *dim 命令
    if lower_first.startswith("*dim") or lower_first == "charn":
        return [
            ParsedCommand(
                raw=source,
                fields=fields,
                name=first,
                source=source,
                kind="matrix_dim",
            )
        ]

    # 处理矩阵赋值命令
    assign_match = MATRIX_ASSIGN_RE.match(source)
    if assign_match:
        indices = tuple(int(x.strip()) for x in assign_match.group(2).split(",") if x.strip() != "")
        return [
            ParsedCommand(
                raw=source,
                fields=fields,
                name=assign_match.group(1),
                source=source,
                kind="matrix_assign",
                matrix_name=assign_match.group(1),
                matrix_indices=indices,
                matrix_value=assign_match.group(3).strip(),
            )
        ]

    result: List[ParsedCommand] = []
    if fields:
        result.append(_make_parsed_command(fields, source))
    return result


# 解析一行物理命令为多条 ParsedCommand(处理 ; 分隔)
def _parse_physical_line(line: str) -> List[ParsedCommand]:
    out: List[ParsedCommand] = []
    for sub in split_commands(line):
        out.extend(_parse_one_command(sub))
    return out


MODULE_PATTERN = re.compile(r"^\s*//-+\s*(\w+)\s*-*")


def decode_out(raw: bytes) -> str:
    """新版导出 UTF-8 优先，兼容旧工程 GBK。"""
    for encoding in ("utf-8-sig", "gbk", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def parse_text(text: str) -> List[ParsedCommand]:
    """解析命令，模块标签仅供拆分 prep 使用。"""
    commands = []
    module = None
    for line in iter_physical_lines(text.lstrip("\ufeff")):
        if COMMENT_LINE_RE.match(line):
            if match := MODULE_PATTERN.match(line):
                module = match[1].upper()
            continue
        for cmd in _parse_physical_line(strip_inline_comment(line)):
            cmd.module = module
            commands.append(cmd)
    return commands
