import unittest
from app.services.chunker_service import chunk_markdown, merge_translated_chunks
from app.services.storage_service import convert_markdown_to_html

class TestBookReaderPipeline(unittest.TestCase):

    def test_chunk_markdown_boundaries_and_overlap(self):
        sample_markdown = """# Chapter 1: Introduction to Microservices

Microservice architecture is an architectural style that structures an application as a collection of services that are highly maintainable and testable.

```python
def connect_database():
    import sqlite3
    return sqlite3.connect("app.db")
```

## Loose Coupling and High Cohesion

Services are loosely coupled, so that a change to one service does not require a change to another service. Each service has a focused set of responsibilities.

### API Gateway Pattern

The API Gateway is the single point of entry for all client requests. It routes requests to the appropriate microservices.
"""
        chunks = chunk_markdown(sample_markdown, target_size=200, overlap_size=50)
        self.assertTrue(len(chunks) > 1, "Should create multiple chunks")
        
        # Verify chunk structures
        for chunk in chunks:
            self.assertIn("index", chunk)
            self.assertIn("text", chunk)
            self.assertTrue(len(chunk["text"]) > 0)

        # Simulate translation output
        translated_chunks = [
            {"index": 0, "translated_text": "# فصل ۱: مقدمه ای بر میکروپایگاه‌ها\n\nمعماری میکروفرمت یک سبک است."},
            {"index": 1, "translated_text": "معماری میکروفرمت یک سبک است.\n\n```python\ndef connect_database():\n    pass\n```\n\n## کاهش وابستگی"},
            {"index": 2, "translated_text": "## کاهش وابستگی\n\nسرویس‌ها به طور کامل از یکدیگر مستقل هستند."}
        ]

        merged = merge_translated_chunks(translated_chunks)
        self.assertIn("# فصل ۱", merged)
        self.assertIn("کاهش وابستگی", merged)
        # Duplicate paragraph should be merged
        self.assertEqual(merged.count("معماری میکروفرمت یک سبک است."), 1)

    def test_markdown_to_html(self):
        md = "# عنوان اصلی\n\nاین یک متن تست است.\n\n```python\nprint('hello')\n```"
        html = convert_markdown_to_html(md)
        self.assertIn("<article class='rtl-reader' dir='rtl'>", html)
        self.assertIn("عنوان اصلی</h1>", html)
        self.assertIn("<pre>", html)

if __name__ == "__main__":
    unittest.main()
