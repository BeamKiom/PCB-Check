import argparse

import uvicorn

if __name__ == '__main__':
    ap = argparse.ArgumentParser(prog='web')
    ap.add_argument('--host', default='127.0.0.1', help='ใส่ 0.0.0.0 เพื่อให้เครื่องอื่นในเครือข่ายเข้าได้')
    ap.add_argument('--port', type=int, default=8000)
    args = ap.parse_args()
    uvicorn.run('web.app:app', host=args.host, port=args.port)
