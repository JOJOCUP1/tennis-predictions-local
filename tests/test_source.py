from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PackagingTests(unittest.TestCase):
    def test_required_files(self):
        for name in ('bot.py', 'README.md', '.env.example', 'requirements.txt', '.gitignore'):
            self.assertTrue((ROOT / name).is_file(), name)

    def test_valid_python(self):
        compile((ROOT / 'bot.py').read_text(encoding='utf-8'), str(ROOT / 'bot.py'), 'exec')

    def test_no_token_in_code(self):
        src = (ROOT / 'bot.py').read_text(encoding='utf-8')
        self.assertIn('os.getenv("BOT_TOKEN"', src)
        self.assertIn('successful_payment', src)
        self.assertIn('pre_checkout', src)


if __name__ == '__main__':
    unittest.main()
