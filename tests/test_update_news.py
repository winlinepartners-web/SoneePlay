import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "update-news.py"
SPEC = importlib.util.spec_from_file_location("update_news", MODULE_PATH)
update_news = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(update_news)


class NewsArchiveTests(unittest.TestCase):
    def test_daily_refresh_keeps_old_articles_and_adds_new_ones(self):
        previous = [
            {
                "title": "Older announcement",
                "url": "https://example.com/older/",
                "published_at": "2026-01-02T10:00:00+00:00",
                "image": "https://images.example.com/older.jpg",
                "title_ru": "Старый анонс",
                "summary_ru": "Сохранённая русская версия",
            },
            {
                "title": "Existing article",
                "url": "https://example.com/existing#top",
                "published_at": "2026-12-01T10:00:00+00:00",
                "image": "https://images.example.com/existing.jpg",
                "title_ru": "Существующая новость",
            },
        ]
        fresh = [
            {
                "title": "Updated article",
                "url": "https://example.com/existing",
                "published_at": "2026-12-02T10:00:00+00:00",
                "summary": "New summary",
                "image": "",
            },
            {
                "title": "Brand new",
                "url": "https://example.com/new",
                "published_at": "2026-12-03T10:00:00+00:00",
                "image": "https://images.example.com/new.jpg",
            },
        ]

        merged = update_news.merge_news_items(previous, fresh)
        by_url = {row["url"].split("#", 1)[0].rstrip("/"): row for row in merged}

        self.assertEqual(len(merged), 3)
        self.assertIn("https://example.com/older", by_url)
        self.assertIn("https://example.com/existing", by_url)
        self.assertIn("https://example.com/new", by_url)
        self.assertEqual(by_url["https://example.com/existing"]["image"], "https://images.example.com/existing.jpg")
        self.assertEqual(by_url["https://example.com/existing"]["title_ru"], "Существующая новость")
        self.assertEqual(by_url["https://example.com/existing"]["summary"], "New summary")
        self.assertEqual(merged[0]["url"], "https://example.com/new")

    def test_empty_feed_does_not_erase_archive(self):
        previous = [{"title": "Keep me", "url": "https://example.com/keep", "published_at": "2026-01-01"}]
        self.assertEqual(update_news.merge_news_items(previous, []), previous)

    def test_funny_moments_are_classified_as_funny(self):
        row = {"source": "Anime Funny Moments", "title": "Unexpected hilarious anime moment"}
        self.assertEqual(update_news.classify_news_category(row), "funny")

    def test_fandom_events_and_fan_art_are_classified_as_fandoms(self):
        row = {"source": "Anime Fandom Culture", "title": "Cosplay convention and fan art community event"}
        self.assertEqual(update_news.classify_news_category(row), "fandoms")


if __name__ == "__main__":
    unittest.main()
