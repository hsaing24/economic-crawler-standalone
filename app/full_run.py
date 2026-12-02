import asyncio
from datetime import datetime
from pathlib import Path
from crawler import Crawler,ROOT
from audit import audit
from coverage_indexes import coverage

async def main():
    output=Path(__file__).resolve().parent.parent/'crawl_runs'/('fresh_table_'+datetime.now().strftime('%Y%m%d_%H%M%S'))
    c=Crawler(output,delay=0.1,problem_limit=0)
    c.queue.append([ROOT+'Api/SideNavigation/Index',0])
    c.queue.append([ROOT+'Custom/%E5%B7%A5%E5%BB%A0%E7%99%BB%E8%A8%98-1',0])
    import json
    (output/'run_config.json').write_text(json.dumps({'source':'fresh_network_only','format':'table_links_v1','uses_previous_html':False,'started_at':datetime.now().astimezone().isoformat()},ensure_ascii=False,indent=2),encoding='utf-8')
    await c.run()
    missing=coverage(output)
    while any(u not in c.seen for u in missing):
        for url in missing:
            if url not in c.seen:
                c.queue.append([url,0])
        await c.run()
        missing=coverage(output)
    audit(output)
    coverage(output)
    print('COMPLETE:',output,flush=True)

if __name__=='__main__':asyncio.run(main())
