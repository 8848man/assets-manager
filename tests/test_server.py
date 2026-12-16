"""HTTP node detail responses for missing nodes and rule conflicts."""
import os
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
import server  # noqa: E402
from engine import RuleConflictError  # noqa: E402


class NodeDetailResponseTest(unittest.TestCase):
    def setUp(self):
        self.handler = object.__new__(server.Handler)
        self.handler._json = Mock()

    def test_missing_node_returns_404_without_keyerror_quotes(self):
        self.handler.path = "/api/node/gone"
        with patch.object(server, "library", return_value=Mock(nodes={})):
            self.handler.do_GET()
        self.handler._json.assert_called_once_with(
            {"error": "노드 없음: gone", "missing": True}, 404)

    def test_rule_conflict_remains_409(self):
        self.handler.path = "/api/node/conflicted"
        with patch.object(server, "library", return_value=Mock()), \
                patch.object(server, "node_detail", side_effect=RuleConflictError("tone", "a", "b")):
            self.handler.do_GET()
        payload, status = self.handler._json.call_args.args
        self.assertEqual(status, 409)
        self.assertEqual(payload["conflict"], {"key": "tone", "first": "a", "second": "b"})
