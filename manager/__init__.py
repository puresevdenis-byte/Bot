"""
Bot Manager Agent

Runs as a lightweight process on VPS (DEPLOY_MODE=vps).
Manages tasks, monitors bot health, and delegates work to the local server
via reverse SSH tunnel.

Entry point: python -m manager
"""
