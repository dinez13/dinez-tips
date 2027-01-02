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
    88,   # Eredivisie
    94,   # Primeira Liga
    203,  # Süper Lig
    144,  # Jupiler Pro League
    179,  # Premiership
    40,   # Championship
    45,   # FA Cup
    48,   # EFL Cup
    143,  # Copa del Rey
    137,  # Coppa Italia
    81,   # DFB Pokal
    66,   # Coupe de France
    307,  # Saudi Pro League
    71,   # Serie A (Brazil)
    128,  # Liga Profesional (Argentina)
    253,  # MLS
]

TUNIS_TZ = datetime.timezone(datetime.timedelta(hours=1))
CANDIDATES_TO_SCAN = 10
MAX_PER_LEAGUE = 1
TARGET_PICKS = 4          # 3-4 matchs propres > 5 matchs forcés
MIN_CONFIDENCE = 68       # Rejette les 55/100
MIN_ODD = 1.35
MAX_ODD = 2.25
MAX_DC_PICKS = 1          # Évite le ticket full 1X / X2
MIN_LEAD_MINUTES = 15     # Ignore matchs déjà lancés ou imminents
REQUEST_DELAY = 7.0


def get_now_tunis():
    return datetime.datetime.now(TUNIS_TZ)


def api_get(url: str, api_key: str, retries: int = 2):
    req = urllib.request.Request(
        url,
        headers={
            "x-apisports-key": api_key,
            "User-Agent": "dinez-tips-bot/2.0",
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
    odds_map = {
        "1": None, "X": None, "2": None,
        "1X": None, "X2": None,
        "over_25": None, "gg_yes": None,
    }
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


def score_candidates(fixture_id: int, api_key: str, home: str, away: str):
    url = f"https://v3.football.api-sports.io/predictions?fixture={fixture_id}"
    status, data = api_get(url, api_key)
    odds_map = extract_odds_map(fixture_id, api_key)

    if status != 200 or not data or not (data.get("response") or []):
        return []

    item = data["response"][0]
    pred = item.get("predictions") or {}
    percent = pred.get("percent") or {}
    under_over = (pred.get("under_over") or "").strip()

    p_home = parse_percent(percent.get("home"))
    p_draw = parse_percent(percent.get("draw"))
    p_away = parse_percent(percent.get("away"))

    options = []

    # 1. Victoire sèche (1X2) — favorise les vrais favoris dans la zone de cote
    if odds_map["1"] is not None and p_home >= 55:
        options.append({
            "market": "1X2",
            "pickFr": f"Victoire {home}",
            "pickEn": f"{home} Win",
            "odd": odds_map["1"],
            "confidence": p_home,
            "is_dc": False,
        })
    if odds_map["2"] is not None and p_away >= 55:
        options.append({
            "market": "1X2",
            "pickFr": f"Victoire {away}",
            "pickEn": f"{away} Win",
            "odd": odds_map["2"],
            "confidence": p_away,
            "is_dc": False,
        })

    # 2. GG / BTTS — score basé sur l'équilibre offensif des deux équipes
    if odds_map["gg_yes"] is not None:
        balance = min(p_home, p_away)
        gg_conf = int(min(86, 48 + balance * 0.95 + (6 if "+2.5" in under_over else 0)))
        if balance >= 24 and gg_conf >= MIN_CONFIDENCE:
            options.append({
                "market": "GG / BTTS",
                "pickFr": "Les 2 équipes marquent (GG)",
                "pickEn": "Both Teams to Score",
                "odd": odds_map["gg_yes"],
                "confidence": gg_conf,
                "is_dc": False,
            })

    # 3. +2.5 buts
    if odds_map["over_25"] is not None and ("+2.5" in under_over or "+3.5" in under_over):
        over_conf = int(min(84, 58 + (p_home + p_away) * 0.18))
        if over_conf >= MIN_CONFIDENCE:
            options.append({
                "market": "Buts",
                "pickFr": "+2.5 buts",
                "pickEn": "Over 2.5 Goals",
                "odd": odds_map["over_25"],
                "confidence": over_conf,
                "is_dc": False,
            })

    # 4. Double chance — seulement si l'adversaire n'est pas un favori lourd
    dc_1x = p_home + p_draw
    if odds_map["1X"] is not None and p_away <= 32 and dc_1x >= 72:
        options.append({
            "market": "Double chance",
            "pickFr": f"{home} ou Nul (1X)",
            "pickEn": f"{home} or Draw (1X)",
            "odd": odds_map["1X"],
            "confidence": min(85, dc_1x - 4),
            "is_dc": True,
        })

    dc_x2 = p_away + p_draw
    if odds_map["X2"] is not None and p_home <= 32 and dc_x2 >= 72:
        options.append({
            "market": "Double chance",
            "pickFr": f"{away} ou Nul (X2)",
            "pickEn": f"{away} or Draw (X2)",
            "odd": odds_map["X2"],
            "confidence": min(85, dc_x2 - 4),
            "is_dc": True,
        })

    # Garde uniquement la zone de cote demandée
    valid = [
        o for o in options
        if o["odd"] is not None and MIN_ODD <= o["odd"] <= MAX_ODD and o["confidence"] >= MIN_CONFIDENCE
    ]
    valid.sort(key=lambda o: (o["confidence"], o["odd"]), reverse=True)
    return valid


def fetch_matches(now_local: datetime.datetime, api_key: str):
    date_str = now_local.strftime("%Y-%m-%d")
    cutoff = now_local + datetime.timedelta(minutes=MIN_LEAD_MINUTES)

    url = f"https://v3.football.api-sports.io/fixtures?date={date_str}&timezone=Africa/Tunis"
    status, data = api_get(url, api_key)
    print(f"[DINEZ] HTTP {status} for {date_str}")
    if status != 200 or not data:
        return []

    raw_matches = data.get("response", [])
    upcoming = []

    for item in raw_matches:
        league_info = item.get("league") or {}
        league_id = league_info.get("id")
        if league_id not in TOP_LEAGUE_IDS:
            continue

        fixture = item.get("fixture") or {}
        status_short = ((fixture.get("status") or {}).get("short") or "").upper()
        if status_short not in ("NS", "TBD"):
            continue

        utc_date = fixture.get("date", "")
        if "T" not in utc_date:
            continue
        dt_local = datetime.datetime.fromisoformat(utc_date.replace("Z", "+00:00")).astimezone(TUNIS_TZ)
        if dt_local < cutoff:
            continue

        teams = item.get("teams") or {}
        fixture_id = fixture.get("id")
        home = (teams.get("home") or {}).get("name") or "TBD"
        away = (teams.get("away") or {}).get("name") or "TBD"
        league = league_info.get("name") or "Football"
        priority = TOP_LEAGUE_IDS.index(league_id)

        upcoming.append((priority, dt_local, fixture_id, league_id, league, home, away))

    upcoming.sort(key=lambda x: (x[0], x[1]))

    # Diversification : 1 match max par championnat
    top_candidates = []
    league_counts = {}
    for row in upcoming:
        lid = row[3]
        if league_counts.get(lid, 0) < MAX_PER_LEAGUE:
            top_candidates.append(row)
            league_counts[lid] = league_counts.get(lid, 0) + 1
            if len(top_candidates) >= CANDIDATES_TO_SCAN:
                break

    print(f"[DINEZ] Upcoming matches scanned: {len(top_candidates)} across {len(league_counts)} leagues")

    scored_matches = []
    for _, dt_local, fixture_id, league_id, league, home, away in top_candidates:
        if not fixture_id:
            continue
        cands = score_candidates(fixture_id, api_key, home, away)
        if not cands:
            continue
        best = cands[0]
        scored_matches.append({
            "league": league,
            "leagueId": league_id,
            "time": dt_local.strftime("%H:%M"),
            "home": home,
            "away": away,
            "market": best["market"],
            "pickFr": best["pickFr"],
            "pickEn": best["pickEn"],
            "odd": best["odd"],
            "confidence": best["confidence"],
            "_is_dc": best["is_dc"],
        })

    scored_matches.sort(key=lambda m: (m["confidence"], m["odd"]), reverse=True)

    selected = []
    dc_count = 0
    for m in scored_matches:
        if m["_is_dc"] and dc_count >= MAX_DC_PICKS:
            continue
        clean = {k: v for k, v in m.items() if not k.startswith("_")}
        selected.append(clean)
        if m["_is_dc"]:
            dc_count += 1
        if len(selected) >= TARGET_PICKS:
            break

    total_odd = 1.0
    for m in selected:
        total_odd *= m["odd"]

    print(f"[DINEZ] Done: {len(selected)} strict picks | Combined odd: {total_odd:.2f}")
    return selected


def main():
    api_key = os.environ.get("API_FOOTBALL_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing API_FOOTBALL_KEY secret in GitHub Actions.")

    now_local = get_now_tunis()
    matches = fetch_matches(now_local, api_key)

    payload = {
        "matchDate": now_local.strftime("%Y-%m-%d"),
        "updatedLabel": now_local.strftime("%d/%m/%Y — %H:%M"),
        "source": "api-football-strict",
        "matches": matches,
    }

    with open("tips.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
