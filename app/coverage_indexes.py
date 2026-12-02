import hashlib
import json
import re
import sys
from collections import defaultdict,Counter
from pathlib import Path
from urllib.parse import urljoin,urlsplit,parse_qs,urlencode
from bs4 import BeautifulSoup
from crawler import ROOT,normalize

def coverage(output):
    output=Path(output)
    d=json.loads((output/'progress.json').read_text(encoding='utf-8'))
    groups=defaultdict(lambda:{'pages':set(),'articles':set(),'max_page':1,'declared_counts':set()})
    for url in d['seen']:
        p=urlsplit(url)
        if p.path.lower()!='/api/news/type':continue
        q=parse_qs(p.query)
        kind=q.get('type',[''])[0]
        raw=output/'raw_html'/(hashlib.sha1(url.encode()).hexdigest()[:12]+'.html')
        if not raw.exists():continue
        s=BeautifulSoup(raw.read_text(encoding='utf-8'),'html.parser')
        main=s.select_one('#main') or s.select_one('main')
        if not main:continue
        g=groups[kind]
        g['pages'].add(int(q.get('page',['1'])[0]))
        m=re.search(r'總筆數\s*[:：]\s*(\d+)',main.get_text(' ',strip=True))
        if m:g['declared_counts'].add(int(m[1]))
        for a in main.select('a[href]'):
            link=normalize(urljoin(url,a['href']))
            path=urlsplit(link)
            if path.netloc!=urlsplit(ROOT).netloc:continue
            if path.path.lower()=='/api/news/page':g['articles'].add(link)
            if path.path.lower()=='/api/news/type':
                z=parse_qs(path.query)
                if z.get('type',[''])[0]==kind:
                    g['max_page']=max(g['max_page'],int(z.get('page',['1'])[0]))
    saved={x['url'] for x in d['manifest']}
    duplicates={x['url'] for x in d['skipped'] if x['reason']=='duplicate_content'}
    problems={x['url']:x['reason'] for x in d['problems']}
    rows=[];missing=[]
    for kind,g in groups.items():
        gaps=sorted(set(range(1,g['max_page']+1))-g['pages'])
        missing.extend(ROOT+'Api/News/Type?'+urlencode({'type':kind,'page':n}) for n in gaps)
        counts=Counter('saved' if u in saved else 'duplicate_content' if u in duplicates else problems.get(u,'unaccounted') for u in g['articles'])
        missing.extend(u for u in g['articles'] if u not in set(d['seen']))
        rows.append({'type':kind,'pages':sorted(g['pages']),'expected_pages':g['max_page'],'missing_pages':gaps,'declared_total':sorted(g['declared_counts']),'listed_articles':len(g['articles']),'article_results':dict(counts)})
    (output/'coverage_indexes.json').write_text(json.dumps({'groups':rows,'missing_urls':list(dict.fromkeys(missing))},ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['# 新聞公告列表分頁核對','','| 類別 | 已抓分頁／預期分頁 | 網頁標示總筆數 | 清單文章數 | 缺漏分頁 | 文章結果 |','|---|---|---|---|---|---|']
    lines += [f"| {r['type']} | {len(r['pages'])}／{r['expected_pages']} | {r['declared_total']} | {r['listed_articles']} | {r['missing_pages']} | {r['article_results']} |" for r in rows]
    lines+=['','此核對限已發現的官方新聞分類列表；不代表全部網站頁數。']
    (output/'coverage_indexes.md').write_text('\n'.join(lines),encoding='utf-8')
    print('INDEX COVERAGE:',rows,'missing URLs:',len(missing),flush=True)
    return list(dict.fromkeys(missing))

if __name__=='__main__':coverage(sys.argv[1])
