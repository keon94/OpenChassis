# SPDX-License-Identifier: MIT
"""The dock's pinned address: what passes as one, how it's kept, that the
link tries it alone, and that pinning another moves the link."""

import json
import asyncio
import sys
import threading
import types
import unittest
from unittest import mock

from engine.dock import service as daemon
from engine.dock.address import AddressError, parse
from tests.engine.test_dock_service import Base, StubDock

PINNED = "EB:E8:BA:43:BA:17"


class ParseTest(unittest.TestCase):

    def test_an_address_is_kept_upper_case_and_trimmed(self):
        self.assertEqual(parse(" eb:e8:ba:43:ba:17 "), PINNED)

    def test_blank_or_none_is_no_pin(self):
        for text in (None, "", "   "):
            self.assertIsNone(parse(text))

    def test_anything_else_is_refused(self):
        for text in ("EB:E8:BA:43:BA", "EB:E8:BA:43:BA:17:00", "EB-E8-BA-43-BA-17",
                     "EB:E8:BA:43:BA:1G", "EBE8BA43BA17", "EB:E8:BA:43:BA:7"):
            with self.subTest(text=text), self.assertRaises(AddressError):
                parse(text)


class PinTest(Base):

    def test_the_pin_is_kept_across_a_restart(self):
        d = self.link()
        out = self.go(daemon.dispatch(d, {"op": "address", "address": PINNED.lower()}))
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["pinned"], PINNED)
        self.assertEqual(daemon.DockLink(StubDock()).pinned, PINNED)

    def test_none_unpins_it(self):
        d = self.link({"pinned": PINNED})
        out = self.go(daemon.dispatch(d, {"op": "address", "address": None}))
        self.assertTrue(out["ok"])
        self.assertIsNone(out["pinned"])
        with open(self.state) as fh:
            self.assertIsNone(json.load(fh)["pinned"])

    def test_a_bad_address_is_refused_and_the_pin_kept(self):
        d = self.link({"pinned": PINNED})
        out = self.go(daemon.dispatch(d, {"op": "address", "address": "nope"}))
        self.assertFalse(out["ok"])
        self.assertIn("not a Bluetooth address", out["error"])
        self.assertEqual(out["pinned"], PINNED)

    def test_a_saved_pin_that_isnt_one_is_dropped(self):
        self.assertIsNone(self.link({"pinned": "nope"}).pinned)

    def test_pinning_another_address_lets_the_connected_dock_go(self):
        d = self.link({"address": "aa:bb:cc:dd:ee:ff"})
        d.address = "aa:bb:cc:dd:ee:ff"
        d.client = mock.AsyncMock()
        self.go(d.pin(PINNED))
        d.client.disconnect.assert_awaited_once()
        self.assertFalse(d.connected)

    def test_pinning_the_connected_address_keeps_the_link(self):
        d = self.link()
        d.address = PINNED.lower()
        d.client = mock.AsyncMock()
        self.go(d.pin(PINNED))
        d.client.disconnect.assert_not_awaited()
        self.assertTrue(d.connected)


class ConnectTest(Base):
    """With a pin, connect tries that address and no other."""

    def setUp(self):
        super().setUp()
        bleak = types.ModuleType("bleak")
        bleak.BleakScanner = mock.Mock()
        bleak.BleakScanner.discover = mock.AsyncMock(return_value=[])
        p = mock.patch.dict(sys.modules, {"bleak": bleak})
        p.start()
        self.addCleanup(p.stop)

    def tried(self, d):
        seen = []

        async def attach(address):
            seen.append(address)
            return False
        d._attach = attach
        d._known_addresses = lambda: ["11:22:33:44:55:66"]
        d._bluez_connect = lambda a: False
        d._dbus_path = lambda a: None
        d.connected = False
        ok = self.go(d.connect())
        return ok, seen

    def test_a_pin_is_the_only_address_tried(self):
        d = self.link({"pinned": PINNED, "address": "aa:bb:cc:dd:ee:ff"})
        ok, seen = self.tried(d)
        self.assertFalse(ok)
        self.assertEqual(seen, [PINNED.lower()])
        self.assertIn(PINNED, d.last_error)

    def test_with_no_pin_the_remembered_and_known_addresses_are_tried(self):
        d = self.link({"address": "aa:bb:cc:dd:ee:ff"})
        ok, seen = self.tried(d)
        self.assertFalse(ok)
        self.assertEqual(seen, ["aa:bb:cc:dd:ee:ff", "11:22:33:44:55:66"])
        self.assertIn("Cooling dock -> Advanced", d.last_error)


    def test_the_link_answers_while_bluez_is_asked(self):
        """BlueZ's tools block for up to 30 s. Run on the link's loop, they
        held every request (the stream's figures among them) for as long."""
        d = self.link({"pinned": PINNED})
        d.connected = False
        release, released = threading.Event(), []

        async def attach(_address):
            return False

        def bluez_connect(_address):
            released.append(release.wait(2))
            return False
        d._attach, d._bluez_connect = attach, bluez_connect
        d._dbus_path, d._known_addresses = (lambda a: None), (lambda: [])

        async def meanwhile():
            task = asyncio.ensure_future(d.connect())
            await asyncio.wait({task}, timeout=0.2)     # the loop is ours again
            self.assertTrue((await daemon.dispatch(d, {"op": "status"}))["ok"])
            release.set()
            return await task
        self.assertFalse(self.go(meanwhile()))
        self.assertEqual(released, [True])

if __name__ == "__main__":
    unittest.main()
