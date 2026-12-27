"""Core test for the exact documented KoSell sensitive-message envelopes."""
from types import SimpleNamespace as N
from unittest import TestCase
from unittest.mock import patch
from plbot import playerokbot as p

class KoSellRedactionTests(TestCase):
    def run_log(self,text,sender='seller'):
        msg=N(text=text,user=N(id=sender,username=sender),images=[])
        chat=N(users=[N(id='seller',username='seller'),N(id='buyer',username='buyer')])
        with patch.object(p,'get_playerok_bot',return_value=N(account=N(id='seller'))),patch.object(p.logger,'info') as log:
            p.PlayerokBot.log_new_message(N(),msg,chat)
        self.assertEqual(msg.text,text)
        return '\n'.join(str(c.args[0]) for c in log.call_args_list)
    def test_delivery_and_guard_hidden(self):
        self.assertTrue(p.KOSELL_CHAT_REDACTION)
        for prefix in ('KoSell: защищённая выдача\n','KoSell: защищённый код\n'):
            out=self.run_log(prefix+'Log-secret\nPass-secret\nGuard-secret')
            self.assertIn('[данные скрыты]',out)
            self.assertNotIn('secret',out)
    def test_regular_seller_and_buyer_preserved(self):
        self.assertIn('hello seller',self.run_log('hello seller'))
        self.assertIn('hello buyer',self.run_log('KoSell: защищённая выдача\nhello buyer','buyer'))
