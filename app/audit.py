import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup
from crawler import ROOT,normalize,attachment,clean,extract

LABELS={'saved':'已保存正文','duplicate_content':'重複正文（已收錄同內容）','external_redirect':'轉到站外','attachment_redirect':'轉到附件','non_html':'非 HTML','no_body':'沒有有效文字正文','redirect_loop':'循環轉址','unaccounted':'尚未釐清'}

def audit(output):
    output=Path(output)
    state=json.loads((output/'progress.json').read_text(encoding='utf-8'))
    source=ROOT+'Api/SideNavigation/Index'
    raw=output/'raw_html'/(hashlib.sha1(source.encode()).hexdigest()[:12]+'.html')
    html=raw.read_text(encoding='utf-8')
    (output/'navigation_source.html').write_text(html,encoding='utf-8')
    soup=BeautifulSoup(html,'html.parser')
    area=soup.select_one('#main') or soup.select_one('main')
    if not area:raise ValueError('網站導覽沒有正文，不可判定完整')
    entries={}
    for a in area.select('a[href]'):
        url=normalize(urljoin(source,a['href']))
        if urlsplit(url).scheme in ('http','https') and urlsplit(url).netloc==urlsplit(ROOT).netloc and not attachment(url):entries.setdefault(url,clean(a.get_text(' ',strip=True)))
    if not entries:raise ValueError('網站導覽沒有項目')
    redirects={r['url']:r['target'] for r in state.get('redirects',[])}
    saved={r['url']:r for r in state['manifest']}
    problems={r['url']:r['reason'] for r in state['problems']}
    skips={r['url']:r['reason'] for r in state['skipped']}
    def resolve(url):
        chain=[];visited=set()
        while url in redirects:
            if url in visited:return url,chain,'redirect_loop'
            visited.add(url);chain.append(url)
            url=redirects[url]
            if urlsplit(url).netloc!=urlsplit(ROOT).netloc:return url,chain,'external_redirect'
            if attachment(url):return url,chain,'attachment_redirect'
        result='saved' if url in saved else problems.get(url,skips.get(url,'unaccounted'))
        return url,chain,result
    rows=[]
    for url,title in entries.items():
        final,chain,result=resolve(url)
        rows.append({'title':title,'url':url,'final_url':final,'redirect_chain':chain,'result':result,'file':saved.get(final,{}).get('file')})
    counts=dict(Counter(r['result'] for r in rows))
    data={'source':source,'total':len(rows),'counts':counts,'entries':rows}
    (output/'navigation_audit.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['# 網站導覽逐筆核對','',f'來源：{source}',f'共 {len(rows)} 個同站入口；轉址會核對最終目的地。','','| 名稱 | 結果 | 原網址 | 最終網址 |','|---|---|---|---|']
    for r in rows:
        title=r['title'].replace('|','／').replace('\n',' ')
        lines.append(f"| {title} | {LABELS.get(r['result'],r['result'])} | [開啟]({r['url']}) | [開啟]({r['final_url']}) |")
    (output/'navigation_audit.md').write_text('\n'.join(lines),encoding='utf-8')
    all_results=Counter(resolve(r['url'])[2] for r in state.get('redirects',[]))
    lines=['# 爬取與網站導覽核對報告',f"已處理 {state['processed']} 個網址；有效 Markdown {state['saved']} 份；待處理 {len(state['queue'])} 個。",'## 網站導覽',f"共 {len(rows)} 個同站入口。",'| 核對結果 | 數量 |','|---|---|']
    lines += [f'| {LABELS.get(k,k)} | {v} |' for k,v in counts.items()]
    lines += ['## 轉址',f"共記錄 {len(state.get('redirects',[]))} 筆轉址；最終結果：{dict(all_results)}。",'同站轉址繼續爬取，站外不爬。附件只記錄網址、不下載或 OCR。','## 異常紀錄']
    lines += [f"- [{r['reason']}]({r['url']})：{r.get('detail','')}" for r in state['problems']]
    lines += ['## 涵蓋範圍','待處理清空代表依公開連結探索完畢；網站導覽不包含所有新聞及未連結頁，不能據此證明整個網站實際頁數。','[文件清單](README.md) · [導覽逐筆比對](navigation_audit.md)']
    report=re.sub(r'(?m)(^\|.*\|)\n\n(?=\|)',r'\1\n','\n\n'.join(lines))
    (output/'REPORT.md').write_text(report,encoding='utf-8')
    print('NAVIGATION AUDIT:',len(rows),counts,flush=True)
    return data

if __name__=="__main__":
    import sys
    audit(sys.argv[1])
