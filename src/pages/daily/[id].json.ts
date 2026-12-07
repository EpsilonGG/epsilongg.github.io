import type { APIContext } from 'astro';
import { readFileSync } from 'node:fs';

import { getDailyReports } from '../../lib/daily';

/**
 * JSON 出口：`/daily/<期号>.json`。
 *
 * 和 HTML 页读的是**同一份** `data/daily/<期号>/report.json`，不另存一份数据——
 * 「一份数据多种 encoding」。给第三方、以后的 App、以及自己写脚本用。
 *
 * 这里刻意不走 Astro 的内容集合对象：schema 里带 `.default([])` / `.default('')`
 * 的字段会在解析时补进对象，出口一旦序列化就会凭空多出正本没有的键
 * （2026-12-07 的 `categories[].summary/highlights/interactions` 就是这么来的）。
 * 闸门要求 `/daily/<期号>.json` 与正本**逐字节相同**，所以直接读原文件、原样输出：
 * 不增删字段、不补默认值、不改缩进与换行。
 */
export async function getStaticPaths() {
  const reports = await getDailyReports();
  return reports.map((report) => ({
    params: { id: report.id },
    props: {
      canonical: readFileSync(
        new URL(`../../../data/daily/${report.id}/report.json`, import.meta.url),
        'utf8'
      ),
    },
  }));
}

export function GET({ props }: APIContext) {
  const { canonical } = props as { canonical: string };
  return new Response(canonical, {
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
    },
  });
}
