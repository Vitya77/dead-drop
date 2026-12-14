import json
import os
import sys
import urllib.request

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8080/api/v1")
OPS_TOKEN = os.environ["OPS_TOKEN"]
CHECK_EMAIL = os.environ["CHECK_EMAIL"]
CHECK_PASSWORD = os.environ["CHECK_PASSWORD"]
MAX_STALE_SECONDS = 60


def call(path: str, headers: dict[str, str] | None = None, body: dict | None = None) -> dict:
    """Send one request and decode the JSON answer.

    :param path: Path below the API base URL.
    :param headers: Extra request headers.
    :param body: JSON body; makes the request a POST.
    :returns: The decoded response.
    """
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"{BASE_URL}{path}", data=data, headers=headers or {})
    if body is not None:
        request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


def main() -> int:
    """Run one availability sample: authenticated read plus scheduler progress.

    :returns: ``0`` when the sample counts as available, ``1`` otherwise.
    """
    token = call("/auth/login", body={"email": CHECK_EMAIL, "password": CHECK_PASSWORD})["accessToken"]
    call("/capsules", headers={"Authorization": f"Bearer {token}"})
    age = call("/ops/status", headers={"X-Ops-Token": OPS_TOKEN})["evaluation"]["ageSeconds"]
    if age is None or age > MAX_STALE_SECONDS:
        print(f"unavailable: scheduler progress is stale ({age})")
        return 1
    print("available")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print(f"unavailable: {error}")
        sys.exit(1)
