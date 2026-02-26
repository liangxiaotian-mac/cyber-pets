import unittest

from cyber_pets.notification_watcher import NotificationWatcher


class NotificationWatcherTests(unittest.TestCase):
    def test_extract_title_from_json_line(self):
        line = '{"event":"deliver","title":"Slack","body":"hello"}'
        title = NotificationWatcher._extract_title_from_line(line)
        self.assertEqual(title, "Slack")

    def test_extract_title_from_json_event_message(self):
        line = '{"eventMessage":"UNNotificationRequest title = 微信, body = hi"}'
        title = NotificationWatcher._extract_title_from_line(line)
        self.assertEqual(title, "微信")

    def test_extract_title_from_plain_line(self):
        line = "usernoted: Delivering notification request title = Calendar Reminder, subtitle = Work"
        title = NotificationWatcher._extract_title_from_line(line)
        self.assertEqual(title, "Calendar Reminder")

    def test_extract_title_returns_none_for_non_title_line(self):
        line = "usernoted: some other log without title field"
        title = NotificationWatcher._extract_title_from_line(line)
        self.assertIsNone(title)

    def test_extract_title_from_event_message_line(self):
        line = '{"eventMessage":"deliver: title=\\\\\"GitHub\\\\\", body=\\\\\"PR merged\\\\\""}'
        title = NotificationWatcher._extract_title_from_line(line)
        self.assertEqual(title, "GitHub")

    def test_extract_title_should_drop_pipeline_noise(self):
        line = 'response: title = >\\n ]>" <response action: closed actIdent: foreground: true text: nil> > successfully processed by pipeline'
        title = NotificationWatcher._extract_title_from_line(line)
        self.assertIsNone(title)

    def test_extract_title_from_un_notification_request_line(self):
        line = "UNNotificationRequest title = 提醒事项, subtitle = 工作"
        title = NotificationWatcher._extract_title_from_line(line)
        self.assertEqual(title, "提醒事项")

    def test_extract_title_should_ignore_hex_like_id(self):
        line = '{"title":"ECA23855A00C4","eventMessage":"UNNotificationRequest title = 测试通知标题, body = hello"}'
        title = NotificationWatcher._extract_title_from_line(line)
        self.assertEqual(title, "测试通知标题")

    def test_extract_fallback_title_from_wechat_pipeline_line(self):
        line = (
            'eventMessage : "Record <NotificationRecord app:\\"com.tencent.xinWeChat\\" '
            'ident:\\"6D5F-51A3\\"> ineligible for pipeline due to summarizationDisabled(globally)"'
        )
        title = NotificationWatcher._extract_fallback_title_from_line(line)
        self.assertEqual(title, "微信（标题不可见）")

    def test_extract_fallback_title_should_ignore_non_pipeline_line(self):
        line = 'eventMessage : "Record <NotificationRecord app:\\"com.tencent.xinWeChat\\"> delivered"'
        title = NotificationWatcher._extract_fallback_title_from_line(line)
        self.assertIsNone(title)


if __name__ == "__main__":
    unittest.main()
