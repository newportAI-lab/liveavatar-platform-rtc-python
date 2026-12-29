"""Exercise the real Data Channel receiver without opening a room."""
import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from liveavatar_rtc.event_dispatcher import EventDispatcher
from liveavatar_rtc.livekit_manager import LiveKitManager


class ResourceTransitionCompatibilityTest(IsolatedAsyncioTestCase):
    async def test_duration_normalization_keeps_event_and_unknown_metadata(self):
        manager = object.__new__(LiveKitManager)
        manager.events = EventDispatcher()
        seen, errors = [], []

        async def receive(event):
            seen.append(event)

        async def protocol_error(error):
            errors.append(error)

        manager.events.add("data_channel_event", receive)
        manager.events.add("protocol_error", protocol_error)
        values = [12500, 2**63 - 1, None, 0, -1, True, False, "12500", 1.5, 12500.0, {}, [1, {}], 2**63]
        for index, value in enumerate(values):
            payload = {"previousResourceId": "a", "nextResourceId": "b", "message": "ok", "nextDurationMs": value, "futureData": {"nested": []}}
            raw = json.dumps({"event": "scene.resourceTransition", "sessionId": "s", "requestId": "", "data": payload, "futureEnvelope": {}})
            await manager._on_data_received(SimpleNamespace(data=raw.encode(), topic="test", participant=None))
            self.assertEqual(len(seen), index + 1)
            event = seen[-1]
            self.assertEqual(event.data["futureData"], {"nested": []})
            self.assertEqual(event.data["nextResourceId"], "b")
            if index < 2:
                self.assertEqual(event.data["nextDurationMs"], value)
            else:
                self.assertNotIn("nextDurationMs", event.data)
            self.assertIn("nextDurationMs", payload)
        await manager._on_data_received(SimpleNamespace(data=b'{"event":"scene.resourceTransition","data":{"previousResourceId":"a","nextResourceId":"b"}}', topic="test", participant=None))
        self.assertEqual(len(seen), len(values) + 1)
        self.assertNotIn("nextDurationMs", seen[-1].data)
        self.assertEqual(errors, [])

    async def test_invalid_duration_does_not_mutate_the_decoded_input_dictionary(self):
        manager = object.__new__(LiveKitManager)
        manager.events = EventDispatcher()
        seen = []

        async def receive(event):
            seen.append(event)

        manager.events.add("data_channel_event", receive)
        invalid_duration = {"unexpected": []}
        payload = {"previousResourceId": "a", "nextResourceId": "b",
                   "nextDurationMs": invalid_duration, "futureData": {"nested": []}}
        message = {"event": "scene.resourceTransition", "sessionId": "s",
                   "requestId": "kept-request", "data": payload}
        packet = SimpleNamespace(data=b"owned-decoded-input", topic="test", participant=None)
        with patch("liveavatar_rtc.livekit_manager.json.loads", return_value=message):
            await manager._on_data_received(packet)

        self.assertEqual(len(seen), 1)
        self.assertIs(message["data"], payload)
        self.assertIs(payload["nextDurationMs"], invalid_duration)
        self.assertIsNot(seen[0].data, payload)
        self.assertNotIn("nextDurationMs", seen[0].data)
        self.assertEqual(seen[0].data["futureData"], {"nested": []})
        self.assertEqual(seen[0].request_id, "kept-request")
