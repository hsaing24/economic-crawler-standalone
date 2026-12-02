import asyncio
import tempfile
import unittest
from unittest.mock import patch
import httpx
from crawler import Crawler,ROOT,extract

class CrawlerTests(unittest.TestCase):
    def test_table_links_and_fallback(self):
        html='<div id="main"></div><article><h2>工廠登記</h2><table><tr><th>序號</th><th>應備書件</th><th>表格</th><th>注意事項</th></tr><tr><td>1</td><td>委託書</td><td><a href="/x.docx">委託書.docx</a></td><td>應附身分證明</td></tr></table></article>'
        _,body,_,files,selector=extract(html,ROOT)
        self.assertEqual(selector,'article')
        self.assertIn('|',body)
        self.assertIn('委託書',body)
        self.assertIn('應附身分證明',body)
        self.assertIn('[委託書.docx]('+ROOT+'x.docx)',body)
        self.assertEqual(files[0]['url'],ROOT+'x.docx')

    def test_merged_cells_keep_row_relationships(self):
        from table_markdown import render
        from bs4 import BeautifulSoup
        html='<table><tr><th>項目</th><th>說明</th></tr><tr><td rowspan="2">申請</td><td>甲</td></tr><tr><td>乙</td></tr></table>'
        body=render(BeautifulSoup(html,'html.parser'),ROOT)
        self.assertIn('| 申請 | 甲 |',body)
        self.assertIn('| 申請 | 乙 |',body)

    def test_empty_download_link_and_literal_pipe(self):
        from table_markdown import render
        from bs4 import BeautifulSoup
        html='<table><tr><th>說明</th><th>文件</th></tr><tr><td>甲|乙</td><td><a href="/form.pdf" title="申請書"></a></td></tr></table>'
        body=render(BeautifulSoup(html,'html.parser'),ROOT)
        self.assertIn('甲\\|乙',body)
        self.assertIn('[申請書]('+ROOT+'form.pdf',body)

    def test_malformed_image_children_and_multiline_titles(self):
        from table_markdown import render
        from bs4 import BeautifulSoup
        html='<img src="/one.png">圖片後的說明<a href="/two.pdf">下載文件</a></img><table><tr><th>文件</th></tr><tr><td><a href="/three.doc" title="文件\r\n提示">表格</a></td></tr></table>'
        body=render(BeautifulSoup(html,'html.parser'),ROOT)
        self.assertIn('圖片後的說明',body)
        self.assertIn(ROOT+'two.pdf',body)
        self.assertNotIn('\r',body)
        self.assertIn('"文件 提示"',body)

    def test_image_map_links_are_discovered(self):
        html='<main>這是一段正常正文內容<map><area href="/Api/ShoppingDistrict/Index?townId=21"></map></main>'
        links=extract(html,ROOT)[2]
        self.assertIn(ROOT+'Api/ShoppingDistrict/Index?townId=21',links)

    def test_same_site_redirects_cycles_and_external_scope(self):
        requested=[]
        def handler(req):
            requested.append(str(req.url))
            routes={'/':('/next',302),'/next':('/body',301),'/outside':('https://example.org/',302),'/loop':('/loop',302)}
            if req.url.path in routes:
                target,status=routes[req.url.path]
                return httpx.Response(status,headers={'location':target})
            return httpx.Response(200,headers={'content-type':'text/html'},text='<main>有效正文應該經過轉址後正常取得<a href="/outside">外站</a><a href="/loop">循環</a></main>')
        real=httpx.AsyncClient
        with tempfile.TemporaryDirectory() as folder, patch('crawler.httpx.AsyncClient',side_effect=lambda **kw:real(transport=httpx.MockTransport(handler),**kw)):
            c=Crawler(folder,delay=0,problem_limit=0)
            asyncio.run(c.run())
            self.assertEqual(c.state['saved'],1)
            self.assertFalse(c.queue)
            self.assertEqual(len(c.state['redirects']),4)
            self.assertTrue(any(x['reason']=='external_redirect' for x in c.state['skipped']))
            self.assertTrue(all(u.startswith(ROOT) for u in requested))
            resumed=Crawler(folder,resume=True)
            self.assertEqual(resumed.state['saved'],1)
            self.assertFalse(resumed.queue)

if __name__=='__main__':unittest.main()
