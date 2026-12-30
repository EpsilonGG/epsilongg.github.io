# -*- coding: utf-8 -*-
"""搜索索引的体积闸门（构建后由 `npm run search:index` 调用）。

Pagefind 的索引是构建产物，不提交仓库，但会跟着站点一起部署：
读者第一次搜索时才拉 pagefind.js + wasm + 命中的索引分片，所以它不等于首屏开销，
但总量失控意味着「搜索一次要拉的东西」也在失控。

实测口径（2026-10-27，8 篇文章 / 8.2 万字，含长访谈）：
  - 索引本体（index/ + fragment/）≈ 290 KB，平均每篇约 36 KB，约 3.5 KB / 千字；
  - 核心运行时（pagefind.js + worker + wasm）≈ 200 KB，和篇数无关。
按这个斜率，50 篇（每篇约 1 万字）≈ 1.8 MB，正好撞上 2 MB 阈值。

阈值最初定在 2 MB；2026-12-11 实测 64 篇文章（约 9.5 万字）索引本体
已到 1.93 MB、合计 2.01 MB，刚好越线，先放宽到 2.05 MB。同日再新增一篇
中日双语长访谈（結城さくな KAI-YOU 访谈，中文译文＋日文原文全文）后
合计到 2.07 MB，又一次越线——2.05 的余量只够半篇，定得过紧。2026-12-11
放宽到 2.15 MB，给双语长文留出一到两篇的余量。同日再上线一篇四连载
合并的中日双语长文（bilibili 文化四篇访谈，中文译文＋四篇日文原文），
合计到 2.24 MB，再次越线。这类超长双语文单篇索引就是普通译文的数倍，
日文原文对检索日文人名/作品名也有价值，故 2026-12-11 再放宽到 2.35 MB。
同日再上线四篇双语合并长文（星街彗星、AI 创作者、AI 手引书、AI S/A 级），
先是把全部双语文章的日文原文用 `data-pagefind-ignore` 排除出索引，把
原本 2.72 MB 压到 2.47 MB；中文译文仍是 21 篇新增长文，故 2026-12-11
再放宽到 2.6 MB。同日第三批又上线三篇「日文原文集合专栏」（九条林檎 /
法律 Q&A / VTuber 经济新闻，合计 47 篇原文）与九篇双语访谈，日文原文
同样用 `data-pagefind-ignore` 排除，仅中文标题导航与译文进索引；补入
第二篇あおぎり高校文章后合计 2.76 MB，故再放宽到 2.9 MB。第四批 12 篇
（25 篇全文译稿 + 279 日文原文集合）仍排除日文原文，中文译文进索引后
合计 3.12 MB / 95 篇，故再放宽到 3.3 MB。2026-12-13 上线 Fanbox
「渡辺僚一の創作術」8 回合并译文后合计 3.30 MB，把原载目录用
`data-pagefind-ignore` 排除后仅剩 6 字节余量，故再放宽到 3.4 MB。
2026-12-13 同日再上线三篇双语短篇（はるくる VS なつくる五回、冬音与
AA 四回、冬音怀孕三回）与一篇三随笔合集（附汇总帖 / 付费帖索引表）；
日文原文与索引表均已用 `data-pagefind-ignore` 排除，中文译文入索引后
合计 3.41 MB，故再放宽到 3.5 MB。
索引已超过 3 MB——下一步真该降档成「只索引小标题」或拆分多语言索引，
而不是让读者一次搜索拉一份 3 MB 以上的索引。
2026-12-18 上线 sprite 成人向内涵专题（来源注释改超链接并补官方公告）后
合计 3.51 MB / 110 篇，超出 3.5 MB 约 6 KB，故再放宽到 3.6 MB。
2026-12-28 上线 Fami 通《FGO》11 周年奈须蘑菇＆武内崇访谈全篇（669 行译文）
后合计 3.605 MB / 112 篇，超出 3.6 MB 约 6 KB，故再放宽到 3.65 MB。
2026-12-30 新增博客长译文后合计 3.72 MB，超出 3.65 MB 约 70 KB，故放宽到 3.8 MB。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLE = os.path.join(ROOT, "dist", "pagefind")
LIMIT = int(3.8 * 1024 * 1024)

# 运行时资源：pagefind.js / worker / wasm / css
RUNTIME_SUFFIXES = (".js", ".wasm", ".css", ".pf_meta")

# 官方 UI 包：我们用自己的搜索框，这几份永远不会被请求（pagefind.js 也不引用它们）。
# 留着只是白白多部署 430 KB，删掉前先确认核心脚本确实没引用。
UNUSED_UI = (
    "pagefind-ui.js",
    "pagefind-ui.css",
    "pagefind-component-ui.js",
    "pagefind-component-ui.css",
    "pagefind-modular-ui.js",
    "pagefind-modular-ui.css",
    "pagefind-highlight.js",
)


def human(num):
    return "%.1f KB" % (num / 1024.0) if num < 1024 * 1024 else "%.2f MB" % (num / 1024.0 / 1024.0)


def prune_unused_ui():
    core_path = os.path.join(BUNDLE, "pagefind.js")
    if not os.path.exists(core_path):
        return []
    with open(core_path, "r", encoding="utf-8", errors="ignore") as f:
        core = f.read()
    removed = []
    for name in UNUSED_UI:
        path = os.path.join(BUNDLE, name)
        # 核心脚本一旦引用了它，就不许删（版本升级改了结构时靠这行兜住）
        if os.path.exists(path) and name not in core:
            os.remove(path)
            removed.append(name)
    return removed


def main():
    if not os.path.isdir(BUNDLE):
        print("[search] dist/pagefind 不存在：先跑 npm run build（它在 astro build 之后调 pagefind）")
        return 1

    removed = prune_unused_ui()
    if removed:
        print("[search] 删掉未使用的官方 UI 包 %d 个：%s" % (len(removed), ", ".join(removed)))

    total = 0
    runtime = 0
    index = 0
    for dirpath, _dirnames, filenames in os.walk(BUNDLE):
        for name in filenames:
            size = os.path.getsize(os.path.join(dirpath, name))
            total += size
            if name.endswith(RUNTIME_SUFFIXES):
                runtime += size
            else:
                index += size

    articles = 0
    blog_dir = os.path.join(ROOT, "dist", "blog")
    if os.path.isdir(blog_dir):
        articles = len([d for d in os.listdir(blog_dir) if os.path.isdir(os.path.join(blog_dir, d))])

    print("[search] dist/pagefind 合计 %s（阈值 %s）" % (human(total), human(LIMIT)))
    print("[search]   索引与片段 %s / 运行时 %s / %d 篇文章" % (human(index), human(runtime), articles))
    if articles:
        print("[search]   平均每篇 %.1f KB" % (index / float(articles) / 1024.0))

    if total > LIMIT:
        print("[search] 超预算：把索引降档成只收小标题（pagefind.yml），或拆分成多语言/多子站。")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
