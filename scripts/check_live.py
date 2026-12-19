"""Check a deployed site from your own computer.

python scripts/check_live.py --site https://your-app.vercel.app --api https://your-api.onrender.com
Add --video clip.mp4 to run one real analysis. The test video is deleted afterwards.
"""

import argparse
import re
import sys
import time
from pathlib import Path

import httpx

sys.stdout.reconfigure(encoding="utf-8")
failures = 0


def check(name: str, passed: bool, hint: str = "") -> bool:
    global failures
    failures += not passed
    print(f"[{'OK' if passed else 'FAILED'}] {name}" + (f"\n     Fix: {hint}" if hint and not passed else ""))
    return passed


def check_site(http: httpx.Client, site: str, api: str) -> None:
    page = http.get(site)
    check("Website opens", page.status_code == 200 and "TruthPulse Video" in page.text,
          "check the Vercel deployment log and the root directory 'frontend'")
    check("Direct link to /app works", http.get(f"{site}/app").status_code == 200,
          "deploy frontend/vercel.json")
    gif = http.get(f"{site}/hero-loop.gif")
    check("Landing GIF is served", gif.content[:3] == b"GIF", "add frontend/public/hero-loop.gif")
    script = re.search(r'src="(/assets/[^"]+\.js)"', page.text)
    code = http.get(site + script.group(1)).text if script else ""
    check("Website points to this API", api in code,
          f"set VITE_API_BASE_URL={api} in Vercel, then redeploy")


def check_api(http: httpx.Client, site: str, api: str) -> bool:
    print("Contacting the API. A sleeping free server needs up to a minute.")
    response = http.get(f"{api}/api/health")
    if not check("API answers", response.status_code == 200, "open the Render log"):
        return False
    health = response.json()
    check("Database is connected", health["db_ok"], "check DATABASE_URL on Render")
    check(f"Database is permanent ({health['db_dialect']})", health["db_dialect"] == "postgresql",
          "set DATABASE_URL to Neon; SQLite data is lost when Render restarts")
    has_key = check("Gemini key is set", health["gemini_configured"], "set GEMINI_API_KEY on Render")
    allowed = http.get(f"{api}/api/health", headers={"Origin": site}).headers
    check("API accepts calls from the website",
          allowed.get("access-control-allow-origin") == site,
          f"set ALLOWED_ORIGINS={site} on Render")
    if has_key:
        blocked = http.post(f"{api}/api/videos/analyze", json={"url": "http://127.0.0.1/a.mp4"})
        check("Private addresses are blocked", blocked.status_code == 400)
    return has_key


def check_chat(http: httpx.Client, api: str) -> None:
    response = http.post(f"{api}/api/chat", json={"question": "In which city is the Eiffel Tower?"})
    if not check("RAG chat answers", response.status_code == 200, response.text[:200]):
        return
    message = response.json()["message"]
    print("     " + message["content"].replace("\n", " "))
    cited = any(c["kind"] == "source" for c in message["citations"])
    check("Answer cites a source", cited, "search found little; add TAVILY_API_KEY on Render")


def check_video(http: httpx.Client, api: str, path: Path) -> None:
    with path.open("rb") as handle:
        response = http.post(f"{api}/api/videos/analyze", files={"file": (path.name, handle)})
    if not check("Video is accepted", response.status_code == 202, response.text[:200]):
        return
    address = f"{api}/api/videos/{response.json()['video_id']}"
    try:
        status, deadline = {}, time.monotonic() + 600
        while status.get("status") not in ("completed", "failed") and time.monotonic() < deadline:
            time.sleep(3)
            latest = http.get(f"{address}/status").json()
            if latest.get("current_stage") != status.get("current_stage"):
                print(f"     {latest.get('progress_pct')}% {latest.get('current_stage')}")
            status = latest
        if check("Analysis completes", status.get("status") == "completed",
                 status.get("error_message") or "it took over 10 minutes"):
            result = http.get(f"{address}/result").json()
            print("     " + result["video"]["overall_summary"])
            for claim in result["claims"]:
                print(f"     {claim['verdict']}: {claim['claim_text_english']} "
                      f"({len(claim['evidence'])} passages)")
            export = http.get(address.replace("/videos/", "/export/") + "?format=csv")
            check("CSV export works", export.status_code == 200 and b"claim_id" in export.content)
    finally:
        check("Test video is deleted", http.delete(address).status_code == 204)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site", required=True, help="Vercel address")
    parser.add_argument("--api", required=True, help="Render address")
    parser.add_argument("--video", type=Path, help="short clip for a full analysis")
    args = parser.parse_args()
    if args.video and not args.video.is_file():
        parser.error(f"file not found: {args.video}")
    site, api = args.site.rstrip("/"), args.api.rstrip("/")
    with httpx.Client(timeout=120, follow_redirects=True) as http:
        try:
            check_site(http, site, api)
            if check_api(http, site, api):
                check_chat(http, api)
                if args.video:
                    check_video(http, api, args.video)
        except httpx.HTTPError as exc:
            check("Connection", False, f"{type(exc).__name__}: check both addresses")
    sys.exit(f"\n{failures} check(s) failed." if failures else print("\nThe live site works."))


if __name__ == "__main__":
    main()
