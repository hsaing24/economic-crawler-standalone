import hashlib
import json
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from crawler import attachment,normalize

class Links(HTMLParser):
    def __init__(self,source):
        super().__init__(convert_charrefs=True)
        self.source=source;self.result=[];self.current=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='base' and a.get('href'):self.source=urljoin(self.source,a['href'])
        if tag=='a':
            url=normalize(urljoin(self.source,a.get('href','')))
            self.current={'url':url,'label':'','title':a.get('title','')} if attachment(url) else None
    def handle_data(self,data):
        if self.current is not None:self.current['label']+=data
    def handle_endtag(self,tag):
        if tag=='a' and self.current is not None:
            self.current['label']=' '.join(self.current['label'].split()) or self.current.pop('title','')
            self.current.pop('title',None)
            if self.current not in self.result:self.result.append(self.current)
            self.current=None

def build(output):
    output=Path(output)
    state=json.loads((output/'progress.json').read_text(encoding='utf-8'))
    index={}
    for url in state['seen']:
        raw=output/'raw_html'/(hashlib.sha1(url.encode()).hexdigest()[:12]+'.html')
        if not raw.exists():continue
        parser=Links(url);parser.feed(raw.read_text(encoding='utf-8'))
        if parser.result:index[url]=parser.result
    state['attachment_pages']=index
    path=output/'progress.json';temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(path)
    (output/'attachment_index.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Attachment pages:',len(index),'link occurrences:',sum(map(len,index.values())),flush=True)
    return index

if __name__=='__main__':build(sys.argv[1])
