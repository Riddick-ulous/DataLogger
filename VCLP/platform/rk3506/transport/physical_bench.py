"""BUILD-011C-03a: isolated loopback read-only physical bench service.

Uses the existing experimental Engineering newline JSON identify framing.
Not a logical ECU or authenticated Engineering session; only identify is
available until the actual physical Engineering owner is integrated.
"""
import argparse
import json
from pathlib import Path
import socket
import socketserver

from vclp_rk3506_link import Link

LIMIT = 65536


def identify(link):
    info = link.probe()
    return {'scope':'PHYSICAL_BENCH_READ_ONLY', 'target':info['target'],
            'identity':info['cid_sha256'], 'identity_kind':'enrolled_rt_cid_sha256',
            'boot':info['boot'], 'firmware':info['status']['fit_sha256'],
            'generation':None, 'catalog_hash':None, 'capabilities':['physical-read-only'],
            'logical_ecu_identity_available':False, 'project_activation_available':False,
            'heartbeats_progressing':info['heartbeats_progressing'], 'status':info['status']}


def dispatch(link, request):
    if request != {'command':'identify'}:
        return {'error':{'code':'ACCESS_DENIED','message':'Only physical identify is enabled'}}
    try:
        return {'result':identify(link)}
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        return {'error':{'code':'SERVICE_STATE','message':str(error)}}


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(8)
        try:
            line = self.rfile.readline(LIMIT + 1)
            if not line.endswith(b'\n') or len(line) > LIMIT:
                raise ValueError('Invalid request size or framing')
            reply = dispatch(self.server.link, json.loads(line))
        except (ValueError, OSError):
            reply = {'error':{'code':'INVALID_REQUEST','message':'Invalid request'}}
        try:
            self.wfile.write((json.dumps(reply)+'\n').encode())
        except OSError:
            pass


class BenchServer(socketserver.TCPServer):
    def __init__(self, link, port):
        if link.target != 'RT-A':
            raise ValueError('RT-A only')
        self.link = link
        super().__init__(('127.0.0.1', port), Handler)


def query(port):
    with socket.create_connection(('127.0.0.1',port), timeout=12) as sock:
        sock.sendall(b'{"command":"identify"}\n')
        with sock.makefile('rb') as stream:
            line = stream.readline(LIMIT+1)
        if not line.endswith(b'\n') or len(line) > LIMIT:
            raise ValueError('Invalid service response')
        reply = json.loads(line)
        if 'error' in reply:
            raise RuntimeError(reply['error']['message'])
        return reply['result']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=47010)
    parser.add_argument('--tools',type=Path)
    parser.add_argument('--registry',type=Path)
    parser.add_argument('--client',action='store_true')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Invalid port')
    if args.client:
        print(json.dumps(query(args.port),indent=2))
        return
    if args.tools is None or args.registry is None:
        parser.error('--tools and --registry are required for server')
    with BenchServer(Link('RT-A',args.registry,args.tools), args.port) as server:
        print('READY 127.0.0.1:'+str(args.port),flush=True)
        server.serve_forever()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError,ValueError,RuntimeError) as error:
        raise SystemExit('FAIL: '+str(error))
