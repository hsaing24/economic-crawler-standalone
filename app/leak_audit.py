"""Independent link discovery and evidence audit; does not modify crawl state."""
import argparse
import asyncio
import hashlib
import json
import re
from collections import Counter,defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin,urlsplit,quote,parse_qs
import httpx
from bs4 import BeautifulSoup
from crawler import ROOT,attachment,normalize,NOISE

def canonical(url):
    url=normalize(url)
    url=quote(url,safe=":/?&=%+@!$'()*,-._~;[]")
    return re.sub(r'%[0-9a-fA-F]{2}',lambda m:m[0].upper(),url)

def eligible(url):
    p=urlsplit(url)
    return p.scheme in ('http','https') and p.netloc==urlsplit(ROOT).netloc and not attachment(url)

def discover(html,source):
    soup=BeautifulSoup(html,'html.parser')
    base=soup.find('base',href=True)
    base=urljoin(source,base['href']) if base else source
    found={}
    def add(value,kind):
        value=value.strip()
        if not value or value.startswith(('#','javascript:','mailto:','tel:','data:')):return
        url=normalize(urljoin(base,value))
        if eligible(url):found.setdefault(url,kind)
    for a in soup.select('a[href],area[href]'):add(a['href'],'href')
    for node in soup.select('[data-url],[data-href],iframe[src],option[value]'):
        for attr in ('data-url','data-href','src','value'):
            value=node.get(attr,'')
            if value.startswith(('/','http://','https://')):add(value,node.name+':'+attr)
    for node in soup.select('[onclick],[onchange]'):
        for attr in ('onclick','onchange'):
            text=node.get(attr,'')
            for m in re.finditer(r"(?:window\.open\s*\(|(?:window\.)?location(?:\.href)?\s*=)\s*['\"]([^'\"]+)['\"]",text):add(m[1],attr)
    for meta in soup.select('meta[http-equiv]'):
        if meta['http-equiv'].lower()=='refresh':
            m=re.search(r'url\s*=\s*[\'\"]?([^\'\"]+)',meta.get('content',''),re.I)
            if m:add(m[1],'meta_refresh')
    return found

async def run(output):
    output=Path(output)
    d=json.loads((output/'progress.json').read_text(encoding='utf-8'))
    auditdir=output/'audits'/datetime.now().strftime('%Y%m%d_%H%M%S')
    auditdir.mkdir(parents=True)
    seen={canonical(u) for u in d['seen']}
    state_evidence=defaultdict(set)
    for kind,rows in [('saved',d['manifest']),('skipped',d['skipped']),('problem',d['problems']),('redirect',d.get('redirects',[]))]:
        for x in rows:state_evidence[canonical(x['url'])].add(kind if kind in ('saved','redirect') else x['reason'])
    for row in d.get('transport_fallbacks',[]):
        state_evidence[canonical(row['url'])].add('http_https_fallback')
    hashurls={hashlib.sha1(u.encode()).hexdigest()[:12]:u for u in d['seen']}
    discovered={}; sources=defaultdict(list)
    raw_count=0
    def process(html,source):
        for url,kind in discover(html,source).items():
            key=canonical(url)
            discovered.setdefault(key,{'url':url,'kind':kind})
            if len(sources[key])<4:sources[key].append(source)
    for path in (output/'raw_html').glob('*.html'):
        source=hashurls.get(path.stem)
        if source:
            raw_count+=1
            process(path.read_text(encoding='utf-8'),source)
            if raw_count % 100 == 0:print('Raw sources checked:',raw_count,flush=True)
    # Include redirect destinations even if not linked in fetched HTML.
    for r in d.get('redirects',[]):
        target=r['target']
        if eligible(target):
            key=canonical(target);discovered.setdefault(key,{'url':target,'kind':'redirect_target'});sources[key].append(r['url'])
    # Live checks are independent from the saved queue: homepage, official navigation,
    # and the first page of each already discovered listing family.
    seeds=[ROOT,ROOT+'Api/SideNavigation/Index']
    for u in d['seen']:
        p=urlsplit(u);q=parse_qs(p.query)
        if (p.path.lower().startswith('/list/') or p.path.lower()=='/api/news/type') and q.get('page',['1'])==['1']:
            seeds.append(u)
    seeds=list(dict.fromkeys(seeds))
    fresh=[];semaphore=asyncio.Semaphore(4)
    async with httpx.AsyncClient(timeout=30,follow_redirects=False) as client:
        async def check(url):
            async with semaphore:
                try:
                    response=await client.get(url)
                    record={'url':url,'status':response.status_code}
                    if response.is_redirect:
                        target=normalize(urljoin(url,response.headers.get('location','')))
                        record['target']=target
                        if eligible(target):
                            key=canonical(target);discovered.setdefault(key,{'url':target,'kind':'fresh_redirect'});sources[key].append(url)
                    elif response.is_success and 'html' in response.headers.get('content-type',''):
                        path=auditdir/(hashlib.sha1(url.encode()).hexdigest()[:12]+'.html')
                        path.write_text(response.text,encoding='utf-8')
                        process(response.text,url)
                    fresh.append(record)
                except httpx.HTTPError as e:fresh.append({'url':url,'error':str(e)})
        await asyncio.gather(*(check(u) for u in seeds))
    missing=[dict(value,sources=sources[key]) for key,value in discovered.items() if key not in seen]
    unexplained=[u for u in d['seen'] if not state_evidence.get(canonical(u))]
    missing_files=[r for r in d['manifest'] if not (output/'pages'/r['file']).exists()]
    thin=[]
    for row in d['manifest']:
        raw=output/'raw_html'/(hashlib.sha1(row['url'].encode()).hexdigest()[:12]+'.html')
        if not raw.exists():continue
        soup=BeautifulSoup(raw.read_text(encoding='utf-8'),'html.parser')
        node=soup.select_one(row.get('selector') or '#main')
        if not node:continue
        for junk in node.select(NOISE+',h1,h2,h3,h4,h5,h6'):
            junk.decompose()
        for a in node.select('a[href]'):
            if attachment(urljoin(row['url'],a['href'])):a.decompose()
        text=re.sub(r'\s+','',node.get_text(' ',strip=True))
        if len(text)<30:
            thin.append({'url':row['url'],'title':row['title'],'body_chars_without_headings':len(text),'images':len(node.select('img')),'iframes':[urljoin(row['url'],n.get('src','')) for n in node.select('iframe[src]')]})
    problems=[]
    for row in d['problems']:
        raw=output/'raw_html'/(hashlib.sha1(row['url'].encode()).hexdigest()[:12]+'.html')
        item=dict(row)
        if raw.exists():
            soup=BeautifulSoup(raw.read_text(encoding='utf-8'),'html.parser')
            node=soup.select_one('#main') or soup.select_one('main') or soup
            for junk in node.select(NOISE):junk.decompose()
            item.update(text_preview=node.get_text(' ',strip=True)[:400],images=len(node.select('img')),iframes=[urljoin(row['url'],n.get('src','')) for n in node.select('iframe[src]')],attachment_links=[urljoin(row['url'],a['href']) for a in node.select('a[href]') if attachment(urljoin(row['url'],a['href']))])
        problems.append(item)
    data={'raw_pages_checked':raw_count,'discovered_same_site_urls':len(discovered),'fresh_checks':fresh,'unprocessed_links':missing,'seen_without_result':unexplained,'missing_markdown_files':missing_files,'thin_documents':thin,'problem_diagnostics':problems}
    (auditdir/'leak_audit.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['# 漏頁獨立核對','',f'核對原始網頁 {raw_count} 份，重新發現同站網址 {len(discovered)} 個，另即時檢查 {len(fresh)} 個入口。','',f'尚未處理的連結：{len(missing)}；已處理但無結果紀錄：{len(unexplained)}；遺失 Markdown：{len(missing_files)}；待確認的短正文：{len(thin)}。','','## 尚未處理的連結','']
    lines += [f"- [{r['kind']}]({r['url']})；出處：{r['sources'][0]}" for r in missing]
    lines+=['','## 尚未取得正文的頁面','']
    lines += [f"- [{r['reason']}]({r['url']})：圖片 {r.get('images','?')} 張；iframe {len(r.get('iframes',[]))} 個；附件 {len(r.get('attachment_links',[]))} 個；文字：{r.get('text_preview','')[:150]}" for r in problems]
    lines+=['','## 短正文（需確認，並非判定漏抓）','']
    lines += [f"- [{r['title']}]({r['url']})：扣除標題後 {r['body_chars_without_headings']} 字，圖片 {r['images']} 張。" for r in thin]
    lines+=['','此方法檢查目前已知公開連結與入口；無法證明沒有完全未被連結的頁面，也不會執行任意 JavaScript 或讀取附件內容。']
    (auditdir/'漏頁核對.md').write_text('\n'.join(lines),encoding='utf-8')
    print('AUDIT_DIR',auditdir,flush=True)
    print('SUMMARY',{'raw':raw_count,'fresh':len(fresh),'discovered':len(discovered),'unprocessed':len(missing),'unexplained':len(unexplained),'missing_files':len(missing_files),'thin':len(thin)},flush=True)
    for row in missing[:15]:print('MISSING',row,flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('output');args=parser.parse_args()
    asyncio.run(run(args.output))
