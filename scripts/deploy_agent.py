"""Deployment script for PulseGTA to Agent Platform (Agent Runtime).

Reads environment configuration from .env and passes environment variables
to `agents-cli deploy` without hardcoding credentials in repo or terminal history.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import dotenv_values

env_path = PROJECT_ROOT / ".env"
if not env_path.exists():
    print("Error: .env file not found!")
    sys.exit(1)

env = dotenv_values(env_path)

project = env.get("GOOGLE_CLOUD_PROJECT", "project-869223d4-d271-4096-be9")
region = "us-central1"
tm_key = env.get("TICKETMASTER_API_KEY", "")
memory_bank_id = env.get("MEMORY_BANK_ID", "5243243573276573696")
use_enterprise = env.get("GOOGLE_GENAI_USE_ENTERPRISE", "true")

env_vars = (
    f"TICKETMASTER_API_KEY={tm_key},"
    f"MEMORY_BANK_ID={memory_bank_id},"
    f"GOOGLE_CLOUD_LOCATION=global,"
    f"GOOGLE_GENAI_USE_ENTERPRISE={use_enterprise}"
)

sa = f"{env.get('PROJECT_NUMBER', '945619688700')}-compute@developer.gserviceaccount.com"

cmd = [
    "agents-cli", "deploy",
    "--project", project,
    "--region", region,
    "--no-confirm-project",
    "--service-account", sa,
    "--no-agent-identity",
    "--env-vars", env_vars,
]

print(f"Deploying agent to Agent Runtime in project '{project}', region '{region}'...")
print(f"Service account: {sa}")
print(f"Configured env vars: TICKETMASTER_API_KEY=[SET], MEMORY_BANK_ID={memory_bank_id}")

res = subprocess.run(cmd, cwd=str(PROJECT_ROOT))
sys.exit(res.returncode)
