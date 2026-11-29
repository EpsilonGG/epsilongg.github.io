"""原推事实层：从 `source_refs[].text` 确定性地取事实，零 LLM / 零联网。

背景（2026-11-21 用户裁决）：周报此前把日报的中文 `people[].summary` 当成
事实源——归栏、作品名、新作信号全在中文句子上判定。日报概括一旦把作品名
截断（『ライムライト・レモネードジャム』被写成「新作」）或拆错
（『放課後シンデレラ 長南陽佳は幼馴染。』被写成「长南阳佳电子书」），
周报就跟着错。原推全文其实早就在 `out/clauses/` 的 `source_refs[].text`
里（M1 L0-a），不需要重新抓、也不需要再叫一次模型。

本模块只做三件事：
1. `primary_text()` / `quoted_text()`：把一条 source_ref 拆成**本推正文**与
   **引用正文**两份独立字段。只有显式 `— https://…/status/<id>` 标记才算引用；
   正文里的 handle 行与裸 URL 不再被误当截断点（2026-11-29 修订）。
2. `title_values()`：从本推正文的 `『』` / `《》` 取作品名，做最小去噪。
   不猜、不翻译、不相似度匹配。
3. `source_facts()`：把若干 source key 的本推正文与作品名合成一条事实文本，
   供筛选 / 归栏 / 新作分流与中文概括并排使用。

中文句子仍然是**表述层**（站点是中文站，日报概括已经付过一次 token），
但每条句子附带 `source_text` 之后，所有「是不是作品 / 是哪个作品 / 有没有
发售信号」的判定都优先看原推；中文只在原推没写时才兜底。
"""
from __future__ import annotations

import re

from .corpus import norm_title

TITLE_RE = re.compile(r"[『《]([^』》]{1,60})[』》]")
# 2026-11-29：只有行首破折号 + 完整 status 链接才算 flatten 引用标记。
# 普通正文里的 handle 行（如 `DLsite (@DLsite_English)`）与裸 URL 都不是引用，
# 不能再当截断点——那会把本推事实整段切掉。
_FLATTENED_QUOTE = re.compile(
    r"(?m)^[ \t]*[—–]{1,3}[ \t]*https?://[^\s]+/([A-Za-z0-9_]{1,15})/status/(\d+)[ \t]*$"
)
_QUOTE_AUTHOR_LINE = re.compile(r"(?m)^[^\n]{1,120}\(@[A-Za-z0-9_]{1,20}\)[ \t]*$")
_RT_PREFIX = re.compile(r"^\s*RT\s+@[A-Za-z0-9_]{1,20}\s*:\s*")
_URL = re.compile(r"https?://\S+")
_NOT_TITLE = re.compile(r"[\d\s/月日時:：\-]+")
_HAS_WORD = re.compile(r"[A-Za-zぁ-んァ-ヶ一-龥]")
# 书名号里也可能是特典 / 版本 / 角色 / 栏目名，这些不是作品题名。
# 只列实测出现过的通用词，遇到新的按同一处补，不做模糊判断。
_NOT_A_WORK = re.compile(
    r"^(?:通常版|限定版|初回版|ダウンロード版|水着ver\.?|神衣ver\.?|"
    r"参加方法|更新履歴|制作スタッフ|スタッフ|ストーリー|アフターストーリー|"
    r"イラスト|ポスター|特典|カード|タペストリー|お知らせ|告知|情報|"
    r"純愛ルート|据膳ルート|その他|注意事項)$"
)
_EMOJI = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF]")


def primary_text(ref: dict | None) -> str:
    """只留这条来源自己的正文。

    2026-11-29 起优先读索引阶段已经拆好的 `origin_text` / `text`（本推正文）；
    旧索引没有这些字段时才按**显式** `— https://…/status/<id>` 标记拆一次。
    不再因正文里出现 handle 或裸 URL 就截断。引用正文请用 `quoted_text()` 单取。
    """
    ref = ref or {}
    if isinstance(ref.get("origin_text"), str):
        return ref["origin_text"]
    text = str(ref.get("text") or "")
    # 与 scripts/daily_clauses.py::split_flattened_quote 同口径：
    # 必须先有显式 status 标记，handle 行才可能是引用块起点。
    markers = list(_FLATTENED_QUOTE.finditer(text))
    if markers:
        before = text[:markers[-1].start()]
        authors = list(_QUOTE_AUTHOR_LINE.finditer(before))
        if authors:
            text = before[:authors[-1].start()]
        else:
            text = before
    text = _RT_PREFIX.sub("", text)
    text = _URL.sub(" ", text)
    return " ".join(text.split())


def quoted_text(ref: dict | None) -> str:
    """引用推正文：结构化字段优先，旧数据仅在有显式标记时拆出。"""
    ref = ref or {}
    value = str(ref.get("quoted_text") or "")
    if value:
        return " ".join(value.split())
    body = str(ref.get("text") or "")
    markers = list(_FLATTENED_QUOTE.finditer(body))
    if not markers:
        return ""
    before = body[:markers[-1].start()]
    authors = list(_QUOTE_AUTHOR_LINE.finditer(before))
    if authors:
        before = before[authors[-1].end():]
    return " ".join(before.split())


def _valid_title(title: str) -> bool:
    if len(title) < 2 or "#" in title or "＃" in title or not _HAS_WORD.search(title):
        return False
    if _NOT_TITLE.fullmatch(title) or _NOT_A_WORK.fullmatch(title):
        return False
    if re.search(r"\d{1,2}\s*[/月-]\s*\d{1,2}[^\n]{0,12}時", title):
        return False
    if re.search(r"(?:情報|お知らせ|更新履歴|参加方法|ゲームソフト)$", title):
        return False
    if "【" in title or "】" in title:
        return False
    if _EMOJI.search(title):
        return False
    # `Amazonギフトカード10,000円分` 这类商品/金额不是作品名。
    if re.search(r"\d[\d,]{2,}\s*(?:円|元)", title):
        return False
    return True


def title_values(text: str) -> list[str]:
    """本推正文里的作品名（归一、保序、去重），只认书名号里的显式题名。"""
    out: list[str] = []
    for match in TITLE_RE.finditer(str(text or "")):
        title = norm_title(match.group(1))
        if _valid_title(title) and title not in out:
            out.append(title)
    return out


def source_facts(refs: dict, keys: list[str] | tuple[str, ...] | set[str]) -> dict:
    """把一组来源键合成事实：text = 本推正文串接，titles = 作品名保序去重。

    `keys` 的调用方负责保序；这里不再排序，因为「最近一条在原推里写了什么」
    会影响人工核对时的阅读顺序，但**不**参与判定优先级。
    """
    texts: list[str] = []
    titles: list[str] = []
    quotes: list[str] = []
    for key in keys or ():
        ref = refs.get(key) or {}
        body = str(ref.get("origin_text") if "origin_text" in ref
                   else primary_text(ref))
        if body:
            texts.append(body)
        for title in (ref.get("origin_titles") or title_values(body)):
            if title not in titles:
                titles.append(title)
        # 引用正文与本推正文**分开保存**：既不混进事实判定，也不静默丢失。
        quote = quoted_text(ref)
        if quote and quote not in quotes:
            quotes.append(quote)
    return {"text": "\n".join(texts), "titles": titles,
            "quoted_text": "\n".join(quotes)}
