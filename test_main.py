import unittest
from unittest.mock import Mock, patch

import main


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        main.stopping = False
        self.addCleanup(setattr, main, 'stopping', False)
        popen = patch('main.subprocess.Popen')
        self.spawn = popen.start()
        self.addCleanup(popen.stop)

    def check_recovery(self, failed):
        services = [main.Service(name, [name]) for name in ('xray', 'tunnel')]
        children = [Mock(pid=i) for i in range(3)]
        for child in children:
            child.poll.return_value = None
        self.spawn.side_effect = children

        def advance(seconds):
            if clock.return_value == 1:
                children[failed].poll.return_value = 17
            if clock.return_value == 4:
                main.signal_handler(15, None)
            clock.return_value += seconds

        with patch('main.time.monotonic', return_value=0) as clock, \
                patch('main.time.sleep', side_effect=advance):
            main.supervise(*services)
        self.assertEqual(self.spawn.call_count, 3)
        self.assertIs(services[failed].process, children[2])
        self.assertIs(services[1 - failed].process, children[1 - failed])
        children[failed].terminate.assert_not_called()
        children[1 - failed].terminate.assert_called_once()
        children[2].terminate.assert_called_once()

    def test_xray_exit(self):
        self.check_recovery(0)

    def test_tunnel_exit(self):
        self.check_recovery(1)

    def test_backoff_and_reset(self):
        service = main.Service('test', ['test'])
        self.spawn.side_effect = OSError('unavailable')
        now = 0
        for delay in (2, 4, 8, 16, 32, 60, 60):
            service.tick(now)
            now += delay
            service.tick(now - 1)
            self.assertEqual(service.retry_at, now)
        self.spawn.side_effect = None
        self.spawn.return_value.poll.return_value = 0
        service.tick(now)
        service.tick(now + 60)
        self.assertEqual(service.retry_at, now + 62)
        main.signal_handler(15, None)
        service.tick(now + 62)
        self.assertEqual(self.spawn.call_count, 8)
