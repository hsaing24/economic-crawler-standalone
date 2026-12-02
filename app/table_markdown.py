"""Render source HTML as Markdown with tables and inline document links."""
import re
import sys
from copy import copy
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup
sys.path.insert(0,str(Path(__file__).resolve().parent/'vendor'))
from markdownify import MarkdownConverter

class Converter(MarkdownConverter):
    def convert_td(self,el,text,parent_tags):
        text=re.sub(r'(?<!\\)\|',r'\\|',text)
        return super().convert_td(el,text,parent_tags)
    def convert_th(self,el,text,parent_tags):
        text=re.sub(r'(?<!\\)\|',r'\\|',text)
        return super().convert_th(el,text,parent_tags)
    def convert_a(self,el,text,parent_tags):
        if not text.strip() and el.get('href') and not el['href'].startswith('#'):
            text=el.get('title') or '連結'
        return super().convert_a(el,text,parent_tags)
    def convert_object(self,el,text,parent_tags):
        url=el.get('data') or el.get('src','')
        return '\n\n[嵌入文件]('+url+')\n\n'+text if url else text
    convert_embed=convert_object
    def convert_iframe(self,el,text,parent_tags):
        url=el.get('src','')
        return '\n\n[嵌入內容]('+url+')\n\n' if url else text
    def convert_video(self,el,text,parent_tags):
        urls=[el.get('src','')]+[n.get('src','') for n in el.find_all('source')]
        return '\n\n'+' '.join('[影片]('+u+')' for u in urls if u)+'\n\n'+text
    def convert_audio(self,el,text,parent_tags):
        return self.convert_video(el,text,parent_tags)

def render(node,url):
    # Broken legacy HTML sometimes gives void elements children. Browsers treat
    # those nodes as following siblings; repair this before Markdown conversion.
    for element in list(node.find_all(['img','br','hr','input','source','embed','meta','link','area','wbr'])):
        cursor=element
        for child in list(element.contents):
            child.extract()
            cursor.insert_after(child)
            cursor=child
    for element in node.select('[title],[alt]'):
        for attr in ('title','alt'):
            if element.get(attr) is not None:element[attr]=re.sub(r'\s+',' ',element[attr]).strip()
    # Resolve relative URLs without fetching embedded resources or files.
    for img in node.select('img[data-src]'):
        if not img.get('src'):img['src']=img['data-src']
    for n in node.select('[href],[src],object[data]'):
        for attr in ('href','src','data'):
            value=n.get(attr)
            if value and not value.startswith(('javascript:','mailto:','tel:','data:','#')):
                n[attr]=urljoin(url,value).replace('|','%7C')
    for n in node.select('.pagination'):
        n.decompose()
    preserved={}
    for index,table in enumerate(list(node.select('table'))):
        if table.parent is None:continue
        if table.find_parent('table') is not None:continue
        # Markdown cannot represent nested tables faithfully. Preserve sanitized
        # HTML for these cases rather than dropping cells or mixing columns.
        if table.find('table') is not None:
            token=f'TABLEHTMLPLACEHOLDER{index}END'
            preserved[token]=str(table)
            table.replace_with(token)
            continue
        rows=[r for r in table.find_all('tr') if r.find_parent('table') is table]
        grid={};maxrow=len(rows);maxcol=0
        for ri,row in enumerate(rows):
            ci=0
            for cell in row.find_all(['th','td'],recursive=False):
                while (ri,ci) in grid:ci+=1
                try:rs=max(1,min(1000,int(cell.get('rowspan',1))));cs=max(1,min(1000,int(cell.get('colspan',1))))
                except (ValueError,TypeError):rs=cs=1
                for dr in range(rs):
                    for dc in range(cs):grid[ri+dr,ci+dc]=cell
                ci+=cs;maxcol=max(maxcol,ci);maxrow=max(maxrow,ri+rs)
        if not rows:continue
        first=rows[0].find_all(['th','td'],recursive=False)
        headers=any(c.name=='th' for c in first) or bool(first and all(c.find(['strong','b']) for c in first)) or any('應備書件' in c.get_text() or '序號'==c.get_text(strip=True) for c in first)
        new=BeautifulSoup('<table></table>','html.parser').table
        for ri in range(maxrow):
            tr=BeautifulSoup('<tr></tr>','html.parser').tr
            for ci in range(maxcol):
                source=grid.get((ri,ci))
                cell=copy(source) if source else BeautifulSoup('<td></td>','html.parser').td
                cell.attrs={};cell.name='th' if ri==0 and headers else 'td'
                tr.append(cell)
            new.append(tr)
        table.replace_with(new)
    result=Converter(heading_style='ATX',bullets='-',wrap=False,table_infer_header=False,keep_inline_images_in=['td','th'],escape_underscores=False).convert(str(node))
    for token,html in preserved.items():result=result.replace(token,html)
    return re.sub(r'\n{3,}','\n\n',result).strip()
