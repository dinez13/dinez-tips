import datetime
import json
import os
import urllib.request


def get_today_local_date():
    tz = datetime.timezone(datetime.timedelta(hours=1))
    now = datetime.datetime.now(tz)
    return now.strftime("%Y-%m-%d"), now.strftime("%d/%m/%Y — %H:%M")


def fetch_matches(date_str: str, token: str):
    url = f"https://api.football-data.org/v4/matches?dateFrom={date_str}&dateTo={date_str}"
    req = urllib.request.Request(
        url,
        headers={
            "X-Auth-Token": token,
            "User-Agent": "dinez-tips-bot/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    matches = []
    for item in data.get("matches", []):
        utc_date = item.get("utcDate", "")
        time_str = ""
        if "T" in utc_date:
            dt = datetime.datetime.fromisoformat(utc_date.replace("Z", "+00:00"))
            dt_local = dt.astimezone(datetime.timezone(datetime.timedelta(hours=1)))
            time_str = dt_local.strftime("%H:%M")

        home = (item.get("homeTeam") or {}).get("name") or "TBD"
        away = (item.get("awayTeam") or {}).get("name") or "TBD"
        league = (item.get("competition") or {}).get("name") or "Football"

        matches.append(
            {
                "league": league,
                "time": time_str,
                "home": home,
                "away": away,
                "pickFr": "À analyser",
                "pickEn": "To analyze",
                "odd": None,
                "confidence": None,
            }
        )
    return matches


def main():
    token = os.environ.get("FOOTBALL_DATA_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Missing FOOTBALL_DATA_TOKEN secret in GitHub Actions.")

    today_iso, label = get_today_local_date()
    matches = fetch_matches(today_iso, token)

    payload = {
        "matchDate": today_iso,
        "updatedLabel": label,
        "source": "football-data.org",
        "matches": matches,
    }

    with open("tips.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
