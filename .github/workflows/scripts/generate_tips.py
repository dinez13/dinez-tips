import datetime
import json
import os
import random

POOL = [
    {"league": "Premier League", "time": "18:30", "home": "Arsenal", "away": "West Ham", "pickFr": "Victoire Arsenal", "pickEn": "Arsenal Win", "odd": 1.48, "confidence": 8},
    {"league": "Serie A", "time": "20:45", "home": "Inter Milan", "away": "Torino", "pickFr": "Plus de 1.5 buts", "pickEn": "Over 1.5 Goals", "odd": 1.35, "confidence": 8},
    {"league": "LaLiga", "time": "21:00", "home": "Real Madrid", "away": "Getafe", "pickFr": "Real Madrid gagne", "pickEn": "Real Madrid Win", "odd": 1.52, "confidence": 9},
    {"league": "Ligue 1", "time": "21:00", "home": "Lyon", "away": "Brest", "pickFr": "Les 2 équipes marquent (BTTS)", "pickEn": "Both Teams To Score", "odd": 1.85, "confidence": 7},
    {"league": "Bundesliga", "time": "17:30", "home": "Bayern Munich", "away": "Augsburg", "pickFr": "Victoire Bayern Munich", "pickEn": "Bayern Munich Win", "odd": 1.32, "confidence": 9},
    {"league": "Champions League", "time": "21:00", "home": "PSG", "away": "Sporting CP", "pickFr": "Plus de 2.5 buts", "pickEn": "Over 2.5 Goals", "odd": 1.66, "confidence": 8},
]

def pick_combo():
    rng = random.Random(datetime.date.today().isoformat())
    for _ in range(200):
        count = rng.choice([3, 4, 5])
        sample = rng.sample(POOL, count)
        total = 1.0
        for m in sample:
            total *= m["odd"]
        if 5.0 <= total <= 10.0:
            return sample
    return POOL[:4]

def main():
    tz = datetime.timezone(datetime.timedelta(hours=1))
    now = datetime.datetime.now(tz)
    today_iso = now.strftime("%Y-%m-%d")
    label = now.strftime("%d/%m/%Y — 10:00")

    payload = {
        "matchDate": today_iso,
        "updatedLabel": label,
        "matches": pick_combo(),
    }

    os.makedirs(os.path.dirname("tips.json") or ".", exist_ok=True)
    with open("tips.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")

if __name__ == "__main__":
    main()
