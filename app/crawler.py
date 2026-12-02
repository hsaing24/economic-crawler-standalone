"""Reconstructed economic bureau crawler. No Ollama dependency."""
import argparse
import asyncio
import hashlib
import json
import re
from collections import deque
from datetime import datetime
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup, NavigableString

ROOT = "https://www.economic.ntpc.gov.tw/"
BINARY = re.compile(r"\.(pdf|docx?|odt|xlsx?|ods|pptx?|odp|zip|rar|7z|jpg|jpeg|png|gif|svg|webp|mp[34]|css|js|ico)$", re.I)
NOISE = "script,style,noscript,nav,header,footer,aside,.breadcrumb,.navbar,.sidebar,.cookie,.navigation,.activity-message,.disability-symbol"

def normalize(url):
    url = urldefrag(url)[0]
    p = urlsplit(url)
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path or '/', p.query, ''))

def clean(text):
    return re.sub(r"\s+", " ", text).strip()

def attachment(url):
    return bool(BINARY.search(urlsplit(url).path)) or any(x in urlsplit(url).path.lower() for x in ('/upload/filemap', '/api/upload/filemap'))

def extract(html, url):
    soup = BeautifulSoup(html, 'html.parser')
    links = []
    attachments = []
    for a in soup.select('a[href],area[href]'):
        link = normalize(urljoin(url, a['href']))
        if urlsplit(link).scheme not in ('http', 'https'):
            continue
        if attachment(link):
            attachments.append({'label': clean(a.get_text(' ', strip=True)), 'url': link})
        else:
            links.append(link)
    title = next((clean(n.get_text(' ', strip=True)) for n in soup.select('.main-title,h1,h2') if clean(n.get_text(' ', strip=True))), clean(soup.title.get_text(' ', strip=True)) if soup.title else '未命名頁面')
    for selector in ('#main', '.case-detail-box', 'main', 'article'):
        node = soup.select_one(selector)
        if node is None:
            continue
        node = BeautifulSoup(str(node), 'html.parser')
        for junk in node.select(NOISE):
            junk.decompose()
        visible = clean(node.get_text(' ', strip=True)).replace(':::','').strip().lower()
        if visible in ('not found','404','找不到網頁'):
            continue
        from table_markdown import render
        body = render(node,url)
        if body and len(re.sub(r'\s|#','', body)) >= 10:
            return title, body, list(dict.fromkeys(links)), attachments, selector
    return title, '', list(dict.fromkeys(links)), attachments, None

class Crawler:
    def __init__(self, output, limit=None, delay=1.0, problem_limit=3, resume=False):
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        (self.output/'pages').mkdir(exist_ok=True)
        self.limit, self.delay, self.problem_limit = limit, delay, problem_limit
        self.state = {'queue': [[ROOT,0]], 'seen': [], 'processed':0, 'saved':0, 'problems':[], 'skipped':[], 'manifest':[], 'hashes':[], 'status':'running'}
        if resume:
            self.state = json.loads((self.output/'progress.json').read_text(encoding='utf-8'))
        self.state.setdefault('redirects', [])
        self.state.setdefault('attachment_pages', {})
        self.state.setdefault('transport_fallbacks', [])
        self.seen = set(self.state['seen'])
        self.hashes = set(self.state['hashes'])
        self.queue = deque(self.state['queue'])

    def checkpoint(self):
        self.state.update(queue=list(self.queue), seen=sorted(self.seen), hashes=sorted(self.hashes))
        for name, data in [('progress.json', self.state), ('manifest.json',self.state['manifest']), ('problems.json',self.state['problems']), ('skipped.json', self.state['skipped']), ('redirects.json', self.state['redirects']), ('attachment_index.json', self.state['attachment_pages'])]:
            path = self.output/name
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
            temp.replace(path)
        (self.output/'README.md').write_text(f"# 爬蟲結果\n\n狀態：{self.state['status']}\n\n已處理：{self.state['processed']}；已儲存：{self.state['saved']}；待處理：{len(self.queue)}\n\n" + '\n'.join(f"- [{x['title']}（{'列表頁' if x.get('page_type')=='listing' else '內容頁'}）](<pages/{x['file']}>)" for x in self.state['manifest']),encoding='utf-8')

    async def run(self):
        baseline_problems = len(self.state['problems'])
        processed_this_run = 0
        self.state['status'] = 'running'
        self.checkpoint()
        async with httpx.AsyncClient(follow_redirects=False, timeout=30, headers={'User-Agent':'NTPC-Economic-Crawler/2.0'}) as client:
            pending_fetches = {}
            async def fetch_one(address):
                try:
                    return await client.get(address)
                except httpx.HTTPError as error:
                    return error
            while self.queue:
                for address, _ in list(self.queue)[:4]:
                    if address not in self.seen and address not in pending_fetches:
                        pending_fetches[address] = asyncio.create_task(fetch_one(address))
                if self.limit and processed_this_run >= self.limit:
                    self.state['status']='page_limit'; break
                url, depth = self.queue.popleft()
                original_url = url
                if url in self.seen:
                    continue
                try:
                    try:
                        response = await pending_fetches.pop(url) if url in pending_fetches else await client.get(url)
                        if isinstance(response, Exception):
                            raise response
                    except httpx.TransportError:
                        if not url.startswith('http://'):
                            raise
                        # Second layer: HTTP connection failure -> try HTTPS on the same host.
                        fallback = 'https://' + url[7:]
                        self.state['transport_fallbacks'].append({'url':url,'target':fallback,'reason':'http_connection_failure'})
                        url = fallback
                        response = await client.get(url)
                    if response.is_redirect:
                        location = response.headers.get('location')
                        target = normalize(urljoin(url, location)) if location else ''
                        record = {'url':url,'status':response.status_code,'target':target}
                        self.state['redirects'].append(record)
                        if not target or urlsplit(target).scheme not in ('http','https'):
                            self.state['problems'].append({'url':url,'reason':'invalid_redirect','detail':target})
                        elif urlsplit(target).netloc != urlsplit(ROOT).netloc:
                            self.state['skipped'].append({'url':url,'reason':'external_redirect','target':target})
                        elif attachment(target):
                            self.state['skipped'].append({'url':url,'reason':'attachment_redirect','target':target})
                        elif target not in self.seen and target not in {x[0] for x in self.queue}:
                            self.queue.append([target,depth+1])
                    else:
                        response.raise_for_status()
                        if 'html' not in response.headers.get('content-type','').lower():
                            self.state['skipped'].append({'url':url,'reason':'non_html'})
                        else:
                            raw = self.output/'raw_html'
                            raw.mkdir(exist_ok=True)
                            (raw/(hashlib.sha1(url.encode()).hexdigest()[:12]+'.html')).write_text(response.text,encoding='utf-8')
                            title, body, links, attachments, selector = extract(response.text,url)
                            self.state['attachment_pages'][url] = attachments
                            queued = {x[0] for x in self.queue}
                            for link in links:
                                if urlsplit(link).netloc == urlsplit(ROOT).netloc and link not in self.seen and link not in queued:
                                    self.queue.append([link,depth+1]); queued.add(link)
                            if not body:
                                self.state['problems'].append({'url':url,'reason':'no_body','detail':'找不到非空的 #main、.case-detail-box、main 或 article；可能為圖片、iframe 或動態內容。'})
                            else:
                                digest = hashlib.sha256(body.encode()).hexdigest()
                                if digest not in self.hashes:
                                    self.hashes.add(digest)
                                    slug = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_',title)[:70].rstrip('. ')
                                    filename = f'{slug}_{hashlib.sha1(url.encode()).hexdigest()[:12]}.md'
                                    (self.output/'pages'/filename).write_text(f'# {title}\n\nURL: {url}\n\n{body}\n',encoding='utf-8')
                                    record={'url':url,'title':title,'file':filename,'selector':selector,'attachments':attachments,'format':'table_links_v1','retrieved_at':datetime.now().astimezone().isoformat(),'page_type':'listing' if urlsplit(url).path.lower().startswith('/list/') or urlsplit(url).path.lower()=='/api/news/type' else 'content'}
                                    self.state['manifest'].append(record)
                                    self.state['saved'] += 1
                                else:
                                    self.state['skipped'].append({'url':url,'reason':'duplicate_content'})
                except (httpx.HTTPError, ValueError) as error:
                    self.state['problems'].append({'url':url,'reason':type(error).__name__,'detail':str(error)})
                self.seen.add(original_url)
                self.seen.add(url)
                self.state['processed'] += 1
                processed_this_run += 1
                if self.problem_limit and len(self.state['problems'])-baseline_problems >= self.problem_limit:
                    self.state['status']='problem_limit'
                self.checkpoint()
                print(f"Processed {self.state['processed']} | collected {self.state['saved']} | pending {len(self.queue)} | problems {len(self.state['problems'])}",flush=True)
                if self.state['status']=='problem_limit':
                    break
                await asyncio.sleep(self.delay)
            for task in pending_fetches.values():
                task.cancel()
            await asyncio.gather(*pending_fetches.values(), return_exceptions=True)
        if not self.queue:
            self.state['status']='public_link_frontier_exhausted'
        self.checkpoint()
        print('Output:',self.output.resolve(),flush=True)
        print('Status:',self.state['status'],flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output')
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--max-pages',type=int)
    parser.add_argument('--problem-limit',type=int,default=3,help='0 means record problems without stopping')
    parser.add_argument('--delay',type=float,default=1)
    args=parser.parse_args()
    if args.resume and not args.output:
        parser.error('--resume requires --output')
    output=args.output or str(Path(__file__).resolve().parent.parent/'crawl_runs'/('manual_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')))
    crawler=Crawler(output,args.max_pages,args.delay,problem_limit=args.problem_limit,resume=args.resume)
    try:
        asyncio.run(crawler.run())
    except KeyboardInterrupt:
        crawler.state['status']='interrupted'
        crawler.checkpoint()
        print('已停止並保留進度。')

if __name__=='__main__':
    main()
