import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

from bot import Storage, Bot, TelegramAPI, poll, Reply


def update(i, uid, text, chat_type="private"):
    return {"update_id": i, "message": {"chat": {"id": uid, "type": chat_type},
                                        "from": {"id": uid}, "text": text}}


class TestBot(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "test.sqlite"
        self.store = Storage(self.path)
        self.bot = Bot(self.store, admins={42})
        self.i = 0

    def tearDown(self):
        self.store.close()
        self.folder.cleanup()

    def send(self, text, uid=7):
        self.i += 1
        return self.bot.handle(update(self.i, uid, text))[1]

    def request(self, details="Тестовая задача"):
        for text in ("Оставить заявку", "Обработка данных", details, "Подтвердить"):
            reply = self.send(text)
        return reply

    def test_request_persisted_after_restart(self):
        self.assertIn("№1", self.request().text)
        self.store.close()
        self.store = Storage(self.path)
        self.assertEqual(self.store.rows()[0][2], "Тестовая задача")

    def test_no_save_before_confirmation_and_cancel(self):
        for text in ("Оставить заявку", "Презентация", "Тестовое описание", "Отмена"):
            self.send(text)
        self.assertEqual([], self.store.rows())
        self.assertIn("меню", self.send("Подтвердить").text)

    def test_validation(self):
        self.send("Оставить заявку")
        self.assertIn("предложенных", self.send("Несуществующая").text)
        self.send("Консультация")
        self.assertIn("символов", self.send("a" * 501).text)
        self.assertIn("символов", self.send("abc").text)
        self.assertIn("Сохранить", self.send("Тестовая задача").text)
        self.assertIn("отмените", self.send("Ещё текст").text)
        self.assertEqual([], self.store.rows())

    def test_isolation(self):
        self.send("Оставить заявку", uid=7)
        self.assertIn("меню", self.send("Презентация", uid=8).text)
        self.assertIsNone(self.bot.handle(update(100, 7, "/start", "group")))

    def test_admin_export(self):
        self.request("=2+2 очень длинное описание")
        self.assertIn("только администратору", self.send("/list").text)
        self.assertIsNone(self.send("/export", uid=7).document)
        self.assertIn("#1", self.send("/list", uid=42).text)
        data = self.send("/export", uid=42).document
        row = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))[0]
        self.assertTrue(row["details"].startswith("'="))
        self.assertNotIn("user_id", row)

    def test_duplicate_update(self):
        self.assertEqual(self.store.save(123, 7, "Консультация", "Описание"),
                         self.store.save(123, 7, "Консультация", "Описание"))
        self.assertEqual(1, len(self.store.rows()))

    def test_poll_mock(self):
        class FakeAPI:
            def __init__(self):
                self.sent = []
                self.offsets = []
            def get_updates(self, offset):
                self.offsets.append(offset)
                return [update(9, 7, "/start")] if len(self.offsets) == 1 else []
            def send(self, chat, reply):
                self.sent.append((chat, reply.text))
        api = FakeAPI()
        poll(api, self.bot, stop_after_batches=2)
        self.assertEqual(api.offsets, [0, 10])
        self.assertIn("меню", api.sent[0][1])

    @patch("bot.request.urlopen")
    def test_transport(self, mock):
        response = MagicMock()
        response.read.return_value = b'{"ok":true,"result":{}}'
        mock.return_value.__enter__.return_value = response
        api = TelegramAPI("123:test_token")
        api.send(42, Reply("Меню", [["FAQ"]]))
        req = mock.call_args.args[0]
        self.assertTrue(req.full_url.endswith("/sendMessage"))
        self.assertIn(b"reply_markup", req.data)
        api.send(42, Reply("CSV", document=b"data"))
        req = mock.call_args.args[0]
        self.assertTrue(req.full_url.endswith("/sendDocument"))
        self.assertIn(b'filename="requests.csv"', req.data)

if __name__ == "__main__":
    unittest.main()
