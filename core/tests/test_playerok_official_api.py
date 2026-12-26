"""Offline checks for the official API-key transport and the existing bot entry points."""
import ast
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import re
import unittest
from unittest.mock import Mock, patch

import requests
import websocket

from playerokapi.account import Account
from playerokapi.exceptions import RequestFailedError, RequestPlayerokError, RequestSendingError, UnauthorizedError
from playerokapi.listener.listener import EventListener
from playerokapi.misc import PERSISTED_QUERIES
from playerokapi.official import API_GRAPHQL_URL, API_WS_URL, FULL_QUERIES, OfficialTransport, api_url, clean_api_key, full_query

KEY = "plk_offline_fixture"


def response(value=None, code=200, headers=None):
    r = requests.Response()
    r.status_code = code
    r.url = API_GRAPHQL_URL
    r.headers.update(headers or {})
    r._content = json.dumps(value).encode() if not isinstance(value, bytes) else value
    return r


def fixture_for(operation):
    known = {
        "viewer": {"viewer": {"id": "seller-id", "username": "seller", "isBlocked": False}},
        "user": {"user": {"id": "seller-id", "__typename": "User", "profile": {"username":"seller"}, "isBlocked": False}},
        "userChats": {"chats": {"edges": [], "pageInfo": {"hasNextPage": False}}},
        "deals": {"deals": {"edges": [], "pageInfo": {"hasNextPage": False}}},
        "transactions": {"transactions": {"edges": [], "pageInfo":{"hasNextPage":False}}},
        "removeItem": {"removeItem": True},
        "uploadChatImageIntoTemporaryStore": {"uploadChatImageIntoTemporaryStore": {"id":"photo"}},
    }
    return response({"data": known[operation]})


class OfficialTransportTests(unittest.TestCase):
    def setUp(self):
        self.transport = OfficialTransport(KEY, "http://local:1234", 10)
        self.addCleanup(self.transport.close)
        self.transport.session.request = Mock()
        self.transport.session.request.return_value = fixture_for("viewer")

    def request(self, operation="viewer", **kwargs):
        return self.transport.request("get", "https://playerok.com/graphql", {
            "Cookie": "legacy=secret", "Authorization": "Bearer different", "X-Test": "raw"
        }, {"operationName": operation, "variables": "{}",
            "extensions": '{"persistedQuery":{"sha256Hash":"old"}}'}, **kwargs)

    def test_api_origin_auth_and_proxy(self):
        self.request()
        args, kwargs = self.transport.session.request.call_args
        self.assertEqual(args, ("POST", API_GRAPHQL_URL))
        self.assertEqual(kwargs["headers"], {"Accept":"application/json","Authorization":"Bearer "+KEY})
        self.assertIs(kwargs["allow_redirects"], False)
        self.assertEqual(kwargs["json"], {"operationName":"viewer", "variables":{}, "query":FULL_QUERIES["viewer"]})
        self.assertFalse(self.transport.session.trust_env)
        self.assertEqual(self.transport.session.proxies["https"], "http://local:1234")
        self.assertTrue(self.transport.session.verify)

    def test_known_operations_have_named_document(self):
        for name, query in FULL_QUERIES.items():
            with self.subTest(operation=name):
                self.assertRegex(query, r"^\s*(query|mutation|subscription)\s+"+name+r"\b")
                if not query.startswith("subscription"):
                    transformed = full_query({"operationName":name, "variables":'{"id":"fixture"}'})
                    self.assertEqual(transformed["query"], query)
                    self.assertEqual(transformed["variables"], {"id":"fixture"})
        self.assertFalse(set(PERSISTED_QUERIES) - set(FULL_QUERIES))
        for filename in ("account.py", "types.py", "listener/listener.py"):
            code = ast.parse((Path(__file__).parents[2]/"playerokapi"/filename).read_text())
            for node in ast.walk(code):
                if isinstance(node, ast.Dict):
                    for key, value in zip(node.keys, node.values):
                        if isinstance(key, ast.Constant) and key.value == "operationName" and isinstance(value, ast.Constant):
                            self.assertIn(value.value, FULL_QUERIES)

    def test_reject_outside_origin_and_unknown_query(self):
        for url in [
            "https://external.example/graphql","https://playerok.com.evil.example/graphql",
            "https://public-api.playerok.com:444/v2/graphql","http://public-api.playerok.com/v2/graphql",
            "https://user@public-api.playerok.com/v2/graphql","https://public-api.playerok.com/v2/rest-api/../secret",
            "https://public-api.playerok.com/v2/graphql?key=abc",
        ]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.transport.request("post", url, {}, {"operationName":"viewer"})
        for payload in [
            {"operationName":"unknown"},{"operationName":"viewer","query":"query viewer { a b }"},
            {"operationName":"chatUpdated"}, {"operationName":"viewer","variables":[]}
        ]:
            with self.assertRaises(ValueError):
                self.transport.request("post", API_GRAPHQL_URL, {}, payload)
        self.transport.session.request.assert_not_called()

    def test_documented_rest_mapping(self):
        self.assertEqual(api_url("https://playerok.com/rest-api/some/path"), "https://public-api.playerok.com/v2/rest-api/some/path")
        self.assertEqual(api_url("https://public-api.playerok.com/v2/rest-api/some/path"), "https://public-api.playerok.com/v2/rest-api/some/path")

    def test_redirect_rate_limit_and_error_redaction(self):
        self.transport.session.request.return_value = response({"redirect":KEY}, 302)
        with self.assertRaises(RequestFailedError) as err:
            self.request()
        self.assertNotIn(KEY,str(err.exception))
        self.assertIsNone(err.exception.response)
        self.transport.session.request.return_value = response({"error":KEY}, 401)
        with self.assertRaises(UnauthorizedError) as err:
            self.request()
        self.assertNotIn(KEY,str(err.exception))
        calls = self.transport.session.request.call_count
        with self.assertRaises(UnauthorizedError):
            self.request()
        self.assertEqual(self.transport.session.request.call_count,calls)
        self.transport.key_rejected = False
        self.transport.session.request.return_value = response({"errors":[{"message":KEY}]})
        with self.assertRaises(RequestPlayerokError) as err:
            self.request()
        self.assertNotIn(KEY,str(err.exception))
        self.assertIsNone(err.exception.response)
        self.transport.session.request.return_value = response({"error":KEY}, 429, {"Retry-After":"60"})
        with self.assertRaises(RequestFailedError):
            self.request()
        calls = self.transport.session.request.call_count
        with self.assertRaises(RequestSendingError):
            self.request()
        self.assertEqual(self.transport.session.request.call_count,calls)

    def test_timeout_and_unconfirmed_mutation_never_replay(self):
        self.transport.session.request.side_effect = requests.Timeout(KEY)
        with self.assertRaises(RequestSendingError) as err:
            self.request("removeItem")
        self.assertNotIn(KEY,str(err.exception))
        self.transport.session.request.assert_called_once()
        self.transport.session.request.side_effect = None
        self.transport.session.request.return_value = response({"data":{"removeItem":None}})
        with self.assertRaises(RequestFailedError):
            self.request("removeItem")
        self.assertEqual(self.transport.session.request.call_count,2)

    def test_multipart_and_empty_attachments(self):
        self.transport.session.request.return_value = fixture_for("uploadChatImageIntoTemporaryStore")
        payload = {"operations": json.dumps({"operationName":"uploadChatImageIntoTemporaryStore","variables":{"file":None}}),
                   "map": '{"1":["variables.file"]}'}
        files = {"1": ("pic.jpg", b"fixture", "image/jpeg")}
        self.transport.request("post", API_GRAPHQL_URL, {}, payload, files)
        kwargs=self.transport.session.request.call_args.kwargs
        self.assertEqual(kwargs["files"],files)
        self.assertEqual(json.loads(kwargs["data"]["operations"])["operationName"],"uploadChatImageIntoTemporaryStore")
        self.assertNotIn("Content-Type",kwargs["headers"])
        self.transport.request("post", API_GRAPHQL_URL, {}, payload, {})
        self.assertEqual(self.transport.session.request.call_args.kwargs["json"]["operationName"], "uploadChatImageIntoTemporaryStore")


class AccountEntrypointTests(unittest.TestCase):
    def test_account_get_chats_deals_transactions_and_remove(self):
        account=Account(api_key=KEY,cookies="token=old;__ddg5_=old",requests_timeout=10)
        self.assertFalse(account.cookies)
        self.assertIsNone(account.token)
        self.assertTrue(account._tmp_cert_path.endswith("cacert.pem"))
        session=account._official.session
        self.addCleanup(session.close)
        calls=[]
        def http(method,url,**kwargs):
            calls.append(kwargs["json"]["operationName"])
            return fixture_for(calls[-1])
        session.request=Mock(side_effect=http)
        self.assertEqual(account.get().id,"seller-id")
        self.assertEqual(account.get_chats().chats,[])
        self.assertEqual(account.get_deals().deals,[])
        self.assertEqual(account.get_transactions().transactions,[])
        self.assertTrue(account.remove_item("fixture"))
        self.assertEqual(calls,["viewer","user","userChats","deals","transactions","removeItem"])
        with self.assertRaises(ValueError):
            clean_api_key("invalid key")
        with self.assertRaises(ValueError):
            Account(api_key="invalid key",cookies="token=legacy")


class WebsocketTests(unittest.TestCase):
    def setUp(self):
        self.account=Mock(api_key=KEY,cookies={},user_agent="unused",proxy=None,_tmp_cert_path="/fixture/ca.pem", id="seller")
        self.account.get_chats.return_value=SimpleNamespace(chats=[])
        self.listener=EventListener(self.account)
        self.listener.ws=Mock()
        self.listener._start_ws_workers=Mock()

    def test_init_ack_ping(self):
        self.listener._send_connection_init()
        init=json.loads(self.listener.ws.send.call_args.args[0])
        self.assertEqual(init,{"type":"connection_init","payload":{"Authorization":"Bearer "+KEY}})
        self.listener.proccess_ws_message(json.dumps({"type":"connection_ack"}))
        subscriptions=[json.loads(c.args[0]) for c in self.listener.ws.send.call_args_list[1:]]
        self.assertEqual({s["payload"]["operationName"] for s in subscriptions},{"chatUpdated","userUpdated"})
        self.listener.proccess_ws_message('{"type":"ping","payload":{"marker":1}}')
        self.assertEqual(json.loads(self.listener.ws.send.call_args.args[0]),{"type":"pong","payload":{"marker":1}})

    def test_redirect_never_sends_bearer(self):
        sock=Mock()
        sock.getstatus.return_value=302
        sock.getsubprotocol.return_value=None
        with patch("playerokapi.listener.listener.websocket.WebSocket", return_value=sock),patch("playerokapi.listener.listener.time.sleep",side_effect=StopIteration):
            gen=self.listener.listen_new_messages()
            with self.assertRaises(RuntimeError):
                next(gen)
        self.assertEqual(sock.connect.call_args.kwargs["url"],API_WS_URL)
        self.assertEqual(sock.connect.call_args.kwargs["redirect_limit"],0)
        self.assertEqual(sock.connect.call_args.kwargs["header"],[])
        sock.send.assert_not_called()
        sock.close.assert_called_once()

    def test_polled_messages_restart_cutoff_and_dedup(self):
        now=datetime.now(timezone.utc)
        self.listener.started_at=now-timedelta(seconds=10)
        old=SimpleNamespace(id="old",created_at=(now-timedelta(seconds=30)).isoformat(),text="old")
        new=SimpleNamespace(id="new",created_at=now.isoformat(),text="new")
        current=SimpleNamespace(id="chat0",last_message=new)
        self.account.get_chats.return_value=SimpleNamespace(chats=[current])
        self.account.get_chat_messages.return_value=SimpleNamespace(messages=[new,old])
        self.listener._parse_message_events=Mock(return_value=["new-event"])
        cursors={}
        result=list(self.listener._poll_api_messages(cursors))
        self.assertEqual(result[-1],"new-event")
        self.assertEqual(list(self.listener._poll_api_messages(cursors)),[])
        self.assertEqual(list(self.listener._poll_api_messages(cursors)),[])
        self.listener._parse_message_events.assert_called_once_with(new,current)


if __name__ == "__main__":
    unittest.main()
