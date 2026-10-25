"""
reset_demo_data.py — Utility script to reset demo data in ExecutionOps.

Usage:
    python reset_demo_data.py

This will:
1. Delete all incidents, recommendations, approvals, status history, and audit events.
2. Re-load the 12 sample incidents.

CAUTION: This is irreversible. Do not run against a database with real data.
"""

import sys
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from src.database import initialize_database, reset_demo_data, DEFAULT_DB_PATH
from src.sample_data import load_sample_data


def main():
    print("=" * 60)
    print("ExecutionOps — Demo Data Reset Utility")
    print("=" * 60)
    print(f"\nDatabase: {DEFAULT_DB_PATH}")
    print("\n⚠️  WARNING: This will delete ALL existing data and reload")
    print("   the 12 sample incidents. This action is irreversible.")

    confirm = input("\nType 'RESET' to confirm, or press Enter to cancel: ").strip()
    if confirm != "RESET":
        print("Reset cancelled.")
        return

    print("\nResetting demo data…")
    initialize_database()
    reset_demo_data()
    load_sample_data()
    print("✅ Demo data reset complete. Restart Streamlit to see the changes.")


if __name__ == "__main__":
    main()
