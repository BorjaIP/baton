#!/usr/bin/env python3
import json
import os
import shutil
import signal
import sys
import time

args = sys.argv[1:]

if "sessions" in args and "export" in args:
    shutil.copyfile(os.environ["BATON_FAKE_ARCHIVE"], args[args.index("--output") + 1])
    print("exported")
    sys.exit(0)

if "sessions" in args:
    if os.environ.get("FAKE_ACPX_ENSURE_FAIL"):
        print(json.dumps({"error": {"code": -32000, "message": "Authentication required"}}))
        sys.exit(1)
    print("ok")
    sys.exit(0)

print(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
    "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "done"}}}}), flush=True)
if os.environ.get("FAKE_ACPX_HANG"):
    signal.signal(signal.SIGINT, lambda *_: sys.exit(130))
    time.sleep(10)
print(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
    "sessionUpdate": "usage_update", "used": 17854, "size": 1000000,
    "cost": {"amount": 0.02, "currency": "USD"},
    "_meta": {"_claude/model": "claude-sonnet"}}}}))
limited = os.environ.get("FAKE_ACPX_QUOTA_AGENTS")
if limited is not None and not set(limited.split(",")) & set(" ".join(args).split()):
    sys.exit(0)
sys.stderr.write("[acpx] error: usage limit reached\n")
sys.exit(1)
