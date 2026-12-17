"""BUILD-011C-03a: isolated loopback read-only physical bench service.

Uses the existing experimental Engineering newline JSON identify framing.
Not a logical ECU or authenticated Engineering session. Identify is default;
an explicitly pinned passive CAN candidate may enable diagnostic readback.
"""
import argparse
import json
import re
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


def dispatch(link, request, can_fit=None):
    try:
        if request == {'command':'identify'}:
            result = identify(link)
            if (can_fit is not None and result['firmware'] == can_fit
                    and result['status']['source'] == 1 and result['boot']['transaction'] != '0'*32):
                result['capabilities'].append('physical-can-diagnostic-read-only')
            return {'result':result}
        if (can_fit is not None and isinstance(request,dict)
                and request.get('command') == 'can-read'):
            if set(request) != {'command','boot','after','limit'}:
                raise ValueError('CAN diagnostic request fields differ')
            boot = request['boot']
            if (not isinstance(boot,dict) or set(boot) != {'transaction','boot_epoch'}
                    or not isinstance(boot['transaction'],str)
                    or not re.fullmatch('[0-9a-f]{32}',boot['transaction'])
                    or boot['transaction'] == '0'*32
                    or type(boot['boot_epoch']) is not int or not 1 <= boot['boot_epoch'] <= 0xffffffff
                    or type(request['after']) is not int or not 0 <= request['after'] <= 0xffffffff
                    or type(request['limit']) is not int or not 1 <= request['limit'] <= 8):
                raise ValueError('Invalid RAM boot, cursor or diagnostic limit')
            return {'result':link.can_read(request['after'],request['limit'],boot,expected_fit=can_fit)}
        return {'error':{'code':'ACCESS_DENIED','message':'Only configured read-only diagnostics are enabled'}}
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        return {'error':{'code':'SERVICE_STATE','message':str(error)}}


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(8)
        try:
            line = self.rfile.readline(LIMIT + 1)
            if not line.endswith(b'\n') or len(line) > LIMIT:
                raise ValueError('Invalid request size or framing')
            reply = dispatch(self.server.link, json.loads(line), self.server.can_fit)
        except (ValueError, OSError):
            reply = {'error':{'code':'INVALID_REQUEST','message':'Invalid request'}}
        try:
            self.wfile.write((json.dumps(reply)+'\n').encode())
        except OSError:
            pass


class BenchServer(socketserver.TCPServer):
    def __init__(self, link, port, *, can_fit=None):
        if link.target != 'RT-A':
            raise ValueError('RT-A only')
        if can_fit is not None and not re.fullmatch('[0-9a-f]{64}',can_fit):
            raise ValueError('Canonical CAN candidate FIT SHA256 required')
        self.link, self.can_fit = link, can_fit
        super().__init__(('127.0.0.1', port), Handler)


def query(port, request=None):
    with socket.create_connection(('127.0.0.1',port), timeout=25) as sock:
        if request is None:
            request = {'command':'identify'}
        sock.sendall((json.dumps(request)+'\n').encode())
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
    parser.add_argument('--can-fit',help='Opt-in passive CAN candidate canonical FIT digest (server only)')
    parser.add_argument('--can-read',type=json.loads,help='Client diagnostic request JSON')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Invalid port')
    if args.client:
        if args.can_fit is not None:
            parser.error('--can-fit is server-only')
        print(json.dumps(query(args.port,args.can_read),indent=2))
        return
    if args.tools is None or args.registry is None:
        parser.error('--tools and --registry are required for server')
    if args.can_read is not None:
        parser.error('--can-read requires --client')
    with BenchServer(Link('RT-A',args.registry,args.tools), args.port, can_fit=args.can_fit) as server:
        print('READY 127.0.0.1:'+str(args.port),flush=True)
        server.serve_forever()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError,ValueError,RuntimeError) as error:
        raise SystemExit('FAIL: '+str(error))
