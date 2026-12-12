"""Start everything with one command:  python run.py

  Landing page + lead intake API  →  http://localhost:8000
  Dashboard, bot and Leads page   →  http://localhost:8501
"""
import os
import subprocess
import sys
import time

here = os.path.dirname(os.path.abspath(__file__))
api_port = os.getenv("API_PORT", "8000")
app_port = os.getenv("APP_PORT", "8501")

procs = [
    subprocess.Popen([sys.executable, "-m", "uvicorn", "api:app", "--host", os.getenv("HOST", "127.0.0.1"), "--port", api_port], cwd=here),
    subprocess.Popen([sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", app_port,
                      "--server.address", os.getenv("APP_ADDRESS", "localhost")], cwd=here),
]
print(f"\nLanding page + API: http://localhost:{api_port}\nDashboard:          http://localhost:{app_port}\n"
      "Press Ctrl+C to stop.\n")
try:
    while all(p.poll() is None for p in procs):
        time.sleep(1)
except KeyboardInterrupt:
    pass
finally:
    for p in procs:
        p.terminate()
