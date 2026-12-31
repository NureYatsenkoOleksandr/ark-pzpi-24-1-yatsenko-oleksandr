"""Send emulator batches to the server in the same way as the firmware does.

    ./build/sim 120 3.5 1 2 | python tools/send_batches.py https://localhost PP-0001 <key> [root.crt]
"""
import ssl
import sys

import httpx


def main() -> int:
    if len(sys.argv) not in (4, 5):
        print(__doc__)
        return 2
    url, serial, key = sys.argv[1:4]
    verify = ssl.create_default_context(cafile=sys.argv[4]) if len(sys.argv) == 5 else True
    with httpx.Client(verify=verify, timeout=15, headers={"X-Device-Serial": serial, "X-Device-Key": key}) as client:
        for line in sys.stdin:
            r = client.post(f"{url.rstrip('/')}/api/v1/telemetry/batch", content=line.encode(),
                            headers={"Content-Type": "application/json"})
            print(r.status_code, r.text, flush=True)
            r.raise_for_status()
    return 0


if __name__ == "__main__":
    sys.exit(main())
