Since we created a virtual environment during setup, run these from the project root:

```bash
source .venv/bin/activate
python3 main.py
```

This starts uvicorn on `http://127.0.0.1:8000` (configurable via `APP_HOST`/`APP_PORT` in .env), and the PDF queue worker will automatically start watching pdf_queue for unprocessed PDFs in the background.

A few notes:
- If .venv doesn't exist yet: `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
- Real API credentials/settings live in .env (git-ignored); .env.example is the template.
- To disable automatic queue processing on startup, set `PDF_QUEUE_ENABLED=false` in .env.
- Since pdf_queue currently has ~13 real, large books, starting the app normally will kick off translating them one by one in the background — that's expected behavior, just be aware it'll start consuming API calls/time immediately.