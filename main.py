import sys
import uvicorn

from app.config import APP_HOST, APP_PORT, APP_RELOAD

# Ensure UTF-8 output encoding for Windows console
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

if __name__ == "__main__":
    print(f"Launching Persian Technical PDF Reader on http://{APP_HOST}:{APP_PORT}")
    uvicorn.run("app.main:app", host=APP_HOST, port=APP_PORT, reload=APP_RELOAD)
