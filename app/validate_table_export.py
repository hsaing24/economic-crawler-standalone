"""Read-only comparison of this run's source responses and Markdown output."""
import hashlib
import html
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urljoin,urlsplit,unquote
from bs4 import BeautifulSoup
from crawler import NOISE

def norm(value):
    return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',value)).lower()

def validate(output):
    output=Path(output)
    state=json.loads((output/'progress.json').read_text(encoding='utf-8'))
    records=[];factory=None
    for i,row in enumerate(state['manifest'],1):
        file=output/'pages'/row['file'];body=file.read_text(encoding='utf-8')
        source=output/'raw_html'/(hashlib.sha1(row['url'].encode()).hexdigest()[:12]+'.html')
        soup=BeautifulSoup(source.read_text(encoding='utf-8'),'html.parser')
        node=soup.select_one(row['selector'])
        if node is None:
            records.append({'url':row['url'],'issue':'missing_source_selector'});continue
        for n in node.select(NOISE+',.pagination'):n.decompose()
        expected_links=[]
        for a in node.select('a[href]'):
            href=a['href']
            if not href or href.startswith(('#','javascript:','tel:','mailto:','data:')):continue
            target=urljoin(row['url'],href).replace('|','%7C')
            if urlsplit(target).scheme in ('http','https'):expected_links.append(target)
        decoded=unquote(html.unescape(body))
        missing_links=sorted({u for u in expected_links if unquote(html.unescape(u)) not in decoded})
        target=norm(body)
        fragments=list(dict.fromkeys(t for t in node.stripped_strings if len(norm(t))>=6))
        missing_text=[t for t in fragments if norm(t) not in target]
        bad_rows=[];table_width=None
        for line in body.splitlines():
            if line.startswith('|'):
                columns=len(re.findall(r'(?<!\\)\|',line))-1
                if table_width is None:table_width=columns
                elif table_width!=columns:bad_rows.append(line[:200])
            else:table_width=None
        if missing_links or missing_text or bad_rows:
            records.append({'url':row['url'],'file':row['file'],'missing_links':missing_links,'text_fragments_to_review':missing_text,'table_rows_to_review':bad_rows})
        if urlsplit(row['url']).path.lower()=='/custom/%e5%b7%a5%e5%bb%a0%e7%99%bb%e8%a8%98-1':
            cells=[line for line in body.splitlines() if re.match(r'^\|\s*\d+\s*\|',line)]
            factory={'file':row['file'],'data_rows':len(cells),'has_five_headers':all(x in body for x in ['**序號**','**應備書件**','**表格**','**範例**','**注意事項**']),'missing_links':missing_links,'missing_fragments':missing_text}
        if i%100==0:print('Format validation:',i,flush=True)
    result={'files_checked':len(state['manifest']),'source_policy':json.loads((output/'run_config.json').read_text(encoding='utf-8')),'factory_registration':factory,'review_items':records}
    (output/'format_validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('FORMAT CHECK:',len(state['manifest']),'review items:',len(records),'factory:',factory,flush=True)
    return result

if __name__=='__main__':validate(sys.argv[1])
