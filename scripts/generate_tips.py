import datetime
import json
import os
import time
import urllib.error
import urllib.request

TOP_LEAGUE_IDS = [
    39,   # Premier League
    140,  # La Liga
    135,  # Serie A
    78,   # Bundesliga
    61,   # Ligue 1
    2,    # Champions League
    3,    # Europa League
    848,  # Conference League
    40,   # Championship
    45,   # FA Cup
    48,   # EFL Cup
    143,  # Copa del Rey
    137,  # Coppa Italia
    81,   # DFB Pokal
    66,   # Coupe de France
    88,   # Eredivisie
    94,   # Primeira Liga
    203,  # Süper Lig
    179,  # Premiership
    144,  # Jupiler Pro League
]

MAX_MATCHES = 6
REQUEST_DELAY = 7.0  # Pause anti-429 entre chaque appel API-Football


def get_today_local_date():
    tz = datetime.timezone(datetime.timedelta(hours=1))
    now = datetime.datetime.now(tz)
    return now.strftime("%Y-%m-%d"), now.strftime("%d/%m/%Y — %H:%M")


def api_get(url: str, api_key: str, retries: int = 2):
    req = urllib.request.Request(
        url,
        headers={
            "x-apisports-key": api_key,
            "User-Agent": "dinez-tips-bot/1.0",
        },
    )
    for attempt in range(retries + 1):
        time.sleep(REQUEST_DELAY)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                status = getattr(resp, "status", 200)
                raw = resp.read().decode("utf-8")
                return status, json.loads(raw)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:300]
            if e.code == 429 and attempt < retries:
                print(f"[DINEZ] 429 rate limit, waiting 15s (retry {attempt + 1}/{retries})...")
                time.sleep(15)
                continue
            print(f"[DINEZ] HTTPError {e.code} on {url}: {body}")
            return e.code, None
        except Exception as e:
            print(f"[DINEZ] Request error on {url}: {e}")
            return 0, None
    return 429, None


def parse_percent(val):
    if not val:
        return 0
    try:
        return int(str(val).replace("%", "").strip())
    except ValueError:
        return 0


def parse_float(val):
    try:
        return float(str(val).replace(",", ".").strip())
    except (ValueError, TypeError):
        return None


def extract_odds_map(fixture_id: int, api_key: str):
    url = f"https://v3.football.api-sports.io/odds?fixture={fixture_id}"
    status, data = api_get(url, api_key)
    odds_map = {"1": None, "X": None, "2": None, "1X": None, "X2": None, "over_25": None, "gg_yes": None}
    if status != 200 or not data:
        return odds_map

    resp_list = data.get("response") or []
    if not resp_list:
        return odds_map

    bookmakers = resp_list[0].get("bookmakers") or []
    bookmakers.sort(key=lambda b: 0 if "bet365" in (b.get("name") or "").lower() else 1)

    for chosen in bookmakers:
        for bet in chosen.get("bets") or []:
            name = (bet.get("name") or "").lower()
            values = bet.get("values") or []

            if "match winner" in name:
                for v in values:
                    val = str(v.get("value"))
                    odd = parse_float(v.get("odd"))
                    if val in ("Home", "1") and odds_map["1"] is None:
                        odds_map["1"] = odd
                    elif val in ("Draw", "X") and odds_map["X"] is None:
                        odds_map["X"] = odd
                    elif val in ("Away", "2") and odds_map["2"] is None:
                        odds_map["2"] = odd

            elif "double chance" in name:
                for v in values:
                    val = str(v.get("value")).lower()
                    odd = parse_float(v.get("odd"))
                    if val in ("home/draw", "1x") and odds_map["1X"] is None:
                        odds_map["1X"] = odd
                    elif val in ("draw/away", "x2") and odds_map["X2"] is None:
                        odds_map["X2"] = odd

            elif "goals over/under" in name:
                for v in values:
                    if str(v.get("value")).lower() == "over 2.5" and odds_map["over_25"] is None:
                        odds_map["over_25"] = parse_float(v.get("odd"))

            elif "both teams score" in name:
                for v in values:
                    if str(v.get("value")).lower() == "yes" and odds_map["gg_yes"] is None:
                        odds_map["gg_yes"] = parse_float(v.get("odd"))

    return odds_map


def build_mixed_pick(fixture_id: int, api_key: str, home: str, away: str):
    url = f"https://v3.football.api-sports.io/predictions?fixture={fixture_id}"
    status, data = api_get(url, api_key)
    odds_map = extract_odds_map(fixture_id, api_key)

    if status != 200 or not data or not (data.get("response") or []):
        if odds_map["1"] and (not odds_map["2"] or odds_map["1"] <= odds_map["2"]):
            return f"{home} ou Nul (1X)", f"{home} or Draw (1X)", "Double chance", odds_map["1X"] or odds_map["1"], None
        if odds_map["2"]:
            return f"{away} ou Nul (X2)", f"{away} or Draw (X2)", "Double chance", odds_map["X2"] or odds_map["2"], None
        return "À analyser", "To analyze", "1X2", None, None

    item = data["response"][0]
    pred = item.get("predictions") or {}
    percent = pred.get("percent") or {}
    under_over = (pred.get("under_over") or "").strip()

    p_home = parse_percent(percent.get("home"))
    p_draw = parse_percent(percent.get("draw"))
    p_away = parse_percent(percent.get("away"))

    candidates = []

    if p_home >= 50:
        candidates.append((p_home, "1X2", f"Victoire {home}", f"{home} Win", odds_map["1"]))
    if p_away >= 50:
        candidates.append((p_away, "1X2", f"Victoire {away}", f"{away} Win", odds_map["2"]))

    if p_home + p_draw >= 62:
        candidates.append((p_home + p_draw, "Double chance", f"{home} ou Nul (1X)", f"{home} or Draw (1X)", odds_map["1X"] or odds_map["1"]))
    if p_away + p_draw >= 62:
        candidates.append((p_away + p_draw, "Double chance", f"{away} ou Nul (X2)", f"{away} or Draw (X2)", odds_map["X2"] or odds_map["2"]))

    if ("+2.5" in under_over or "+3.5" in under_over) and odds_map["over_25"]:
        candidates.append((66, "Buts", "+2.5 buts", "Over 2.5 Goals", odds_map["over_25"]))

    if p_home >= 30 and p_away >= 30 and odds_map["gg_yes"]:
        candidates.append((64, "GG / BTTS", "Les 2 équipes marquent (GG)", "Both Teams to Score", odds_map["gg_yes"]))

    if not candidates:
        if p_home >= p_away:
            return f"{home} ou Nul (1X)", f"{home} or Draw (1X)", "Double chance", odds_map["1X"] or odds_map["1"], p_home + p_draw
        else:
            return f"{away} ou Nul (X2)", f"{away} or Draw (X2)", "Double chance", odds_map["X2"] or odds_map["2"], p_away + p_draw

    candidates.sort(key=lambda c: (1 if c[4] is not None else 0, c[0]), reverse=True)
    conf, market, pick_fr, pick_en, odd = candidates[0]
    return pick_fr, pick_en, market, odd, conf


def fetch_matches(date_str: str, api_key: str):
    url = f"https://v3.football.api-sports.io/fixtures?date={date_str}&timezone=Africa/Tunis"
    status, data = api_get(url, api_key)
    print(f"[DINEZ] HTTP {status} for {date_str}")
    if status != 200 or not data:
        return []

    raw_matches = data.get("response", [])
    print(f"[DINEZ] API-Football total matches for {date_str}: {len(raw_matches)}")

    filtered = []
    for item in raw_matches:
        league_info = item.get("league") or {}
        league_id = league_info.get("id")
        if league_id not in TOP_LEAGUE_IDS:
            continue

        fixture = item.get("fixture") or {}
        teams = item.get("teams") or {}

        utc_date = fixture.get("date", "")
        time_str = ""
        if "T" in utc_date:
            dt = datetime.datetime.fromisoformat(utc_date.replace("Z", "+00:00"))
            dt_local = dt.astimezone(datetime.timezone(datetime.timedelta(hours=1)))
            time_str = dt_local.strftime("%H:%M")

        fixture_id = fixture.get("id")
        home = (teams.get("home") or {}).get("name") or "TBD"
        away = (teams.get("away") or {}).get("name") or "TBD"
        league = league_info.get("name") or "Football"
        priority = TOP_LEAGUE_IDS.index(league_id)

        filtered.append((priority, time_str, fixture_id, league, home, away))

    filtered.sort(key=lambda x: (x[0], x[1]))
    top_candidates = filtered[:MAX_MATCHES]

    matches = []
    for _, time_str, fixture_id, league, home, away in top_candidates:
        if fixture_id:
            pick_fr, pick_en, market, odd, conf = build_mixed_pick(fixture_id, api_key, home, away)
        else:
            pick_fr, pick_en, market, odd, conf = "À analyser", "To analyze", "1X2", None, None

        matches.append(
            {
                "league": league,
                "time": time_str,
                "home": home,
                "away": away,
                "market": market,
                "pickFr": pick_fr,
                "pickEn": pick_en,
                "odd": odd,
                "confidence": conf,
            }
        )

    matches.sort(key=lambda m: (1 if m["odd"] is not None else 0, m["confidence"] or 0), reverse=True)
    with_odd = sum(1 for m in matches if m["odd"] is not None)
    analyzed = sum(1 for m in matches if m["pickFr"] == "À analyser")
    print(f"[DINEZ] Done: {len(matches)} matches, {with_odd} with odd, {analyzed} analyzed")
    return matches


def main():
    api_key = os.environ.get("API_FOOTBALL_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing API_FOOTBALL_KEY secret in GitHub Actions.")

    today_iso, label = get_today_local_date()
    matches = fetch_matches(today_iso, api_key)

    payload = {
        "matchDate": today_iso,
        "updatedLabel": label,
        "source": "api-football",
        "matches": matches,
    }

    with open("tips.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
