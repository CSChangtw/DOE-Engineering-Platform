"""The backend with an empty temporary database and one administrator. Run from backend/."""

import os
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as folder:
    os.environ["DATABASE_URL"] = f"sqlite:///{folder}/e2e.db"
    sys.path.insert(0, os.getcwd())
    from fake_ai_service import serve

    os.environ |= {
        "ANTHROPIC_BASE_URL": serve(), "ANTHROPIC_API_KEY": "test", "AGENT_MODEL": "test-model",
        "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1",
    }
    subprocess.run(
        [sys.executable, "-m", "app.cli", "create-admin"],
        input="boss\n王主任\ncorrect horse 42\n", text=True, encoding="utf-8", check=True,
        env=os.environ | {"PYTHONIOENCODING": "utf-8"},
    )
    import uvicorn

    uvicorn.run("app.main:app", port=int(sys.argv[1]), log_level="warning")
