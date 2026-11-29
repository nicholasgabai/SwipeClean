"""Bind SwipeClean to loopback and, optionally, the selected Mac LAN interface."""
from contextlib import ExitStack
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from ipaddress import IPv4Address, IPv4Network
import re
import subprocess
import threading


def wifi_interface():
    ports = subprocess.check_output(
        ['/usr/sbin/networksetup', '-listallhardwareports'], text=True
    )
    devices = re.findall(r'^Hardware Port: (?:Wi-Fi|AirPort)\nDevice: (\S+)$', ports, re.M)
    if len(devices) != 1:
        raise ValueError('Could not identify one Wi-Fi device. Pass --interface DEVICE with --lan.')
    return devices[0]


def interface_address(device):
    if not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9]*', device):
        raise ValueError('Invalid interface name.')
    result = subprocess.run(
        ['/usr/sbin/ipconfig', 'getifaddr', device], capture_output=True, text=True
    )
    if result.returncode or not result.stdout.strip():
        raise ValueError(f'{device} has no IPv4 address. Check its Wi-Fi connection.')
    ip = IPv4Address(result.stdout.strip())
    if not any(ip in IPv4Network(block) for block in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError(f'{device} needs a private LAN IPv4 address.')
    return str(ip)


def check_listener(address, port):
    conn = HTTPConnection(address, port, timeout=4)
    try:
        conn.request('GET', '/')
        response = conn.getresponse()
        if response.status != 403 or response.read(256) != b'{"error": "Use the private launch URL"}':
            raise ValueError(f'Unexpected response from {address}:{port} (HTTP {response.status}).')
    finally:
        conn.close()


def serve(handler, addresses, port, token, interface):
    with ExitStack() as stack:
        servers = []
        for address in addresses:
            server = stack.enter_context(ThreadingHTTPServer((address, port), handler))
            port = server.server_port
            servers.append(server)
        for server in servers:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            stack.callback(worker.join)
            stack.callback(server.shutdown)
        for address in addresses:
            try:
                check_listener(address, port)
            except (OSError, ValueError) as exc:
                raise ValueError(f'HTTP check failed on {address}:{port}: {exc}. On this Mac start with ./swipe-clean.') from exc
        print(f'On this Mac: http://127.0.0.1:{port}/?key={token}', flush=True)
        if interface:
            print(f'On your phone ({interface}): http://{addresses[1]}:{port}/?key={token}', flush=True)
            print('Use the phone link on the same trusted Wi-Fi. LAN HTTP is unencrypted.', flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
