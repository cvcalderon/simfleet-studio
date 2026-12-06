from __future__ import annotations

import unittest

from simfleet_web.desktop import DesktopSessionMonitor


class DesktopSessionMonitorTests(unittest.TestCase):
    def test_last_tab_closes_after_grace_period(self) -> None:
        monitor = DesktopSessionMonitor(close_grace_seconds=5)
        monitor.enable()
        monitor.heartbeat("browser-client", now=10)
        monitor.disconnect("browser-client", now=12)

        self.assertFalse(monitor.should_shutdown(now=16.9))
        self.assertTrue(monitor.should_shutdown(now=17))

    def test_reload_cancels_pending_shutdown(self) -> None:
        monitor = DesktopSessionMonitor(close_grace_seconds=5)
        monitor.enable()
        monitor.heartbeat("old-page", now=10)
        monitor.disconnect("old-page", now=12)
        monitor.heartbeat("reloaded-page", now=13)

        self.assertFalse(monitor.should_shutdown(now=30))

    def test_closing_one_of_multiple_tabs_keeps_application_running(self) -> None:
        monitor = DesktopSessionMonitor(close_grace_seconds=5)
        monitor.enable()
        monitor.heartbeat("first-tab", now=10)
        monitor.heartbeat("second-tab", now=10)
        monitor.disconnect("first-tab", now=12)

        self.assertFalse(monitor.should_shutdown(now=30))

    def test_stale_browser_session_eventually_closes(self) -> None:
        monitor = DesktopSessionMonitor(
            close_grace_seconds=5,
            stale_after_seconds=20,
        )
        monitor.enable()
        monitor.heartbeat("crashed-tab", now=10)

        self.assertFalse(monitor.should_shutdown(now=30))
        self.assertTrue(monitor.should_shutdown(now=35))


if __name__ == "__main__":
    unittest.main()
