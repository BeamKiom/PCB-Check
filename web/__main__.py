import argparse

import uvicorn


def server_options(host, port):
    # ไม่เก็บ IP และเวลาเข้าใช้ของคนที่เข้าเว็บ
    # uvicorn เชื่อ X-Forwarded-For เฉพาะที่มาจาก 127.0.0.1 (Tailscale Funnel) คนนอกจึงปลอม IP หนีโควตาไม่ได้
    return {'host': host, 'port': port, 'access_log': False, 'server_header': False,
            'proxy_headers': True, 'forwarded_allow_ips': '127.0.0.1'}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(prog='web')
    ap.add_argument('--host', default='127.0.0.1', help='ใส่ 0.0.0.0 เพื่อให้เครื่องอื่นในเครือข่ายเข้าได้')
    ap.add_argument('--port', type=int, default=8000)
    args = ap.parse_args()
    uvicorn.run('web.app:app', **server_options(args.host, args.port))
