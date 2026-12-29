from pathlib import Path
import runpy
import socket
import struct
import unittest
from unittest.mock import patch

wifi = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'generic/wifi.py'))
announce = wifi['announce']
connection = wifi['connection']


class DiscoveryTest(unittest.TestCase):
    def test_active_address(self):
        for result, expected in [
            (b'a2core-wifi\n192.0.2.13/24\n', ('a2core-wifi', '192.0.2.13')),
            (b'a2core-wifi\n', ('', '')),
            (b'', ('', '')),
        ]:
            with patch.dict(connection.__globals__, nm=lambda *args, **kwargs: result):
                self.assertEqual(connection(), expected)

    @patch('socket.gethostname', return_value='a2core-12345678')
    @patch('socket.socket')
    def test_refresh(self, factory, hostname):
        announce('a2core-wifi', '192.0.2.13')
        sender = factory.return_value.__enter__.return_value
        sender.bind.assert_called_once_with(('192.0.2.13', 5353))
        sender.setsockopt.assert_any_call(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, b'wlan0\0')
        sender.setsockopt.assert_any_call(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        packet, dest = sender.sendto.call_args.args
        self.assertEqual(dest, ('224.0.0.251', 5353))
        self.assertEqual(struct.unpack('!6H', packet[:12]), (0, 0x8400, 0, 1, 0, 0))
        self.assertEqual(packet[12:-14], b'\x0fa2core-12345678\x05local\0')
        self.assertEqual(struct.unpack('!HHIH4s', packet[-14:]),
                         (1, 0x8001, 120, 4, socket.inet_aton('192.0.2.13')))

    @patch('socket.gethostname', return_value='a2core-12345678')
    @patch('socket.socket')
    def test_no_setup_or_other_network(self, factory, hostname):
        for profile in ('a2core-setup', 'a2core-trial', '', 'other'):
            announce(profile, '10.42.0.1')
        hostname.return_value = 'a2core'
        announce('a2core-wifi', '192.0.2.1')
        factory.assert_not_called()

    @patch('socket.gethostname', return_value='a2core-12345678')
    @patch('socket.socket', side_effect=OSError('link down'))
    def test_discovery_failure_is_nonfatal(self, factory, hostname):
        with patch('builtins.print') as log:
            announce('a2core-wifi', '192.0.2.1')
            log.assert_called_once()
