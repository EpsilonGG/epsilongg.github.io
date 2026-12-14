"""账号显示名解析与叙述文本归一化（V2 / Gplus / weekly 共用）。

背景（2026-12-08）：261207-gp 的正文把时间线账号写成 handle（kisaragiyu），
把被转发作者写成原始显示名（泉彩　SAI　IZUMI）或 handle（ac______）。
根因有两条：

1. `scripts/v2/base_index.py` 把 `metadata.author_name`（图片 alt 里的**原作者**
   名字）挂到 `metadata.account`（时间线账号）上，题面的显示名表整张是错的；
2. 发布闸门只拦 `@handle`，裸 handle 一律放行；`gplus_publish.py` 还会把裸
   handle 当成「已点名原作者」。

单一真源（只读，绝不写回）：
* voice  : src/config/daily-roster.json          accounts[].name
* galgame: src/config/daily-roster-galgame.json  accounts[].name（weekly 同表）
* gplus  : src/config/gplus-roster.json          accounts[].name
* gplus 名单外原作者: data/gplus-author-names.json  handle -> 原始显示名

`metadata.author_name` 只描述原作者，**不能**当作时间线账号的显示名。

所有函数都是纯函数（除文件读取），归一化幂等。不修改任何源数据文件。
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ROSTER_FILES = {
    "voice": "src/config/daily-roster.json",
    "galgame": "src/config/daily-roster-galgame.json",
    "gplus": "src/config/gplus-roster.json",
}
AUTHOR_NAMES = "data/gplus-author-names.json"

_CJK = r"\u3400-\u4DBF\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF"
_LEAD_DECOR = re.compile(r"^[\s\u3000\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]+")
_LEAD_TAG = re.compile(r"^(?:【[^】]{0,20}】|\[[^\]]{0,20}\]|（[^）]{0,20}）)\s*")
_STATUS_MARK = re.compile(r"[@＠#]")
_BRACKET = re.compile(r"[（(\[【「『〈《{]")
_INVALID = re.compile(r"^(?:RT\b|Pinned\b|https?://|@|＠)", re.I)
_CJK_RUN = re.compile(rf"^([{_CJK}]+(?:[ \u3000][{_CJK}]+)*)")
_LATIN_RUN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9 ._&'+-]*)")

# 裸 handle 替换的安全边界：纯数字（'3'/'2026'）和过短的 handle 在中文正文里
# 可能是日期或普通缩写，绝不自动改写；name == handle 时也无需改写。
_SAFE_HANDLE = re.compile(r"^[A-Za-z0-9_]{4,20}$")


def normalize_display_name(raw: object) -> str:
    """把原始显示名压成叙述里用的短名；无法可靠识别时返回空串。

    * 含 CJK 时只保留开头的 CJK 连续段：`泉彩　SAI　IZUMI` -> `泉彩`，
      `泉彩@C109日曜日` -> `泉彩`，`🌹七拡ベア子(かな)🦋` -> `七拡ベア子`。
    * 纯罗马字名原样保留（`YURiKA`、`47NEWS`、`Kizuna AI`）。
    * `RT @…` / `Pinned` / URL / `@handle` 不是人名，返回空串。
    * 幂等：`normalize_display_name(normalize_display_name(x)) == ...`。
    """
    text = str(raw or "").strip()
    if not text or _INVALID.match(text):
        return ""
    text = _LEAD_DECOR.sub("", text).strip()
    # 拉丁名 + 日文读音（`SMEE／スミー`、`Kizuna AI / キズナアイ`）是两个
    # 并列名称，不是「CJK 名 + 罗马字别名」，照原样保留（既有题面/测试依赖）。
    if re.match(rf"^[A-Za-z0-9][A-Za-z0-9 .&'+-]*\s*[／/]\s*[{_CJK}]", text):
        return text
    while True:
        stripped = _LEAD_TAG.sub("", text).strip()
        if stripped == text:
            break
        text = stripped
    if not text:
        return ""
    cuts = [m.start() for rx in (_STATUS_MARK, _BRACKET) if (m := rx.search(text))]
    if cuts:
        text = text[: min(cuts)].strip()
    if not text:
        return ""
    match = _CJK_RUN.match(text)
    if match:
        return re.sub(r"[\s\u3000]+", " ", match.group(1)).strip() or text
    match = _LATIN_RUN.match(text)
    if match:
        return match.group(1).strip() or text
    return ""


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=8)
def load_author_names(root: Path | None = None) -> dict[str, str]:
    """名单外原作者的原始显示名：handle(lower) -> 原始显示名（不归一化）。"""
    root = root or ROOT
    data = _read_json(root / AUTHOR_NAMES)
    return {
        str(k).lower(): str(v).strip()
        for k, v in data.items()
        if k and v
    }


def load_roster_names(kind: str, root: Path | None = None) -> dict[str, str]:
    """名单显示名：handle(lower) -> 归一化后的显示名。"""
    root = root or ROOT
    rel = ROSTER_FILES.get(kind)
    if not rel:
        return {}
    data = _read_json(root / rel)
    accounts = data.get("accounts") or data.get("people") or []
    out: dict[str, str] = {}
    for account in accounts:
        handle = str(account.get("handle") or "").lower().lstrip("@")
        name = normalize_display_name(account.get("name"))
        if handle and name:
            out[handle] = name
    return out


@lru_cache(maxsize=16)
def load_names(kind: str, root: Path | None = None) -> dict[str, str]:
    """叙述可用的全部显示名：名单优先，名单外原作者次之。"""
    root = root or ROOT
    names = {h: normalize_display_name(v) for h, v in load_author_names(root).items()}
    names = {h: v for h, v in names.items() if v}
    names.update(load_roster_names(kind, root))  # roster 覆盖缓存
    return names


def display_for(handle: str, kind: str, root: Path | None = None) -> str:
    """handle -> 叙述用显示名；无可靠显示名时返回空串（调用方自己兜底）。"""
    key = str(handle or "").lower().lstrip("@")
    return load_names(kind, root).get(key, "")


@lru_cache(maxsize=16)
def _rewrite_specs(kind: str, root: Path | None) -> tuple[
    tuple[tuple[str, str], ...], re.Pattern[str] | None, dict[str, str]
]:
    """一次性准备替换表；1443 个 handle 不能逐条每次重新编译正则。"""
    raw_pairs: list[tuple[str, str]] = []
    for raw in load_author_names(root).values():
        short = normalize_display_name(raw)
        if short and short != raw and len(raw) >= 4:
            raw_pairs.append((raw, short))
    raw_pairs.sort(key=lambda pair: -len(pair[0]))

    handles: list[str] = []
    mapping: dict[str, str] = {}
    for handle, short in load_names(kind, root).items():
        if not short or short.lower() == handle.lower() or not _SAFE_HANDLE.match(handle):
            continue
        # `c109 -> C` 这类缓存别名不能拿去改写正文：C109 是漫展届次/摊位
        # 等常见标记，裸串替换会把「C109周四」变成「C周四」（261213 事故）。
        # 一位显示名 + 带数字的 handle 不构成可靠的 bare-handle 证据。
        if len(short) < 2 and any(ch.isdigit() for ch in handle):
            continue
        handles.append(handle)
        mapping[handle.lower()] = short
    pattern = None
    if handles:
        # 长的先出现，避免 `sora` 抢在 `sora_hajime` 前匹配（后面还有边界保护）。
        handles.sort(key=len, reverse=True)
        pattern = re.compile(
            r"(?<![A-Za-z0-9_@/])(?:"
            + "|".join(re.escape(h) for h in handles)
            + r")(?![A-Za-z0-9_])",
            re.I,
        )
    return tuple(raw_pairs), pattern, mapping


def rewrite_prose(text: object, kind: str, root: Path | None = None) -> str:
    """把叙述里已知 handle 与原显示名替换成归一化显示名。

    只动纯文本字段，不碰 URL（`/` 在前缀里被排除）、`@handle` 链接标签
    （`@` 在前缀里被排除）、source key 或 JSON 结构。源数据文件保持原样。
    """
    value = str(text or "")
    if not value:
        return value
    raw_pairs, pattern, mapping = _rewrite_specs(kind, root or ROOT)
    for raw, short in raw_pairs:
        if raw in value:
            value = value.replace(raw, short)
    if pattern:
        value = pattern.sub(
            lambda m: mapping.get(m.group(0).lower(), m.group(0)), value
        )
    return value
