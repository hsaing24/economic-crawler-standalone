import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'app'))

def main():
    parser=argparse.ArgumentParser(description='Standalone Economic Bureau crawler')
    parser.add_argument('--check',action='store_true',help='Check imports and packaged results without crawling')
    args=parser.parse_args()
    if args.check:
        import httpx,bs4,markdownify
        import crawler,table_markdown,audit,coverage_indexes
        result=ROOT/'crawl_runs'/'fresh_table_20261126_175755'
        manifest=json.loads((result/'manifest.json').read_text(encoding='utf-8'))
        missing=[r['file'] for r in manifest if not (result/'pages'/r['file']).is_file()]
        print(json.dumps({'status':'ok' if not missing else 'missing_files','packaged_documents':len(manifest),'missing_files':missing,'program_location':str(ROOT),'httpx_location':httpx.__file__,'bs4_location':bs4.__file__,'crawler_location':crawler.__file__},ensure_ascii=False,indent=2))
        return 0 if not missing else 1
    from full_run import main as crawl
    asyncio.run(crawl())
    return 0

if __name__=='__main__':raise SystemExit(main())
