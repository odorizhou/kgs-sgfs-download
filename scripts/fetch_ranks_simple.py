import httpx
import time
import re
import csv
from pathlib import Path
from collections import Counter

DATA = Path(__file__).resolve().parent.parent / "data"

with open(DATA / 'results.md', 'r') as f:
    lines = f.readlines()

usernames = set()
for line in lines[1:]:
    parts = [p.strip() for p in re.split(r'\|', line.strip()) if p.strip()]
    if len(parts) >= 7:
        usernames.add(parts[0])

print(f"Loaded {len(usernames)} users")


def get_user_rank(client, user):
    url = f'https://gokgs.com/gameArchives.jsp?user={user}'
    r = client.get(url, headers={'User-Agent': 'Mozilla/5.0'})

    if 'Sorry' in r.text:
        return 'No Games'

    escaped = re.escape(user)
    pattern = rf'>{escaped}\s*\[([^\]]*)\]<'
    matches = re.findall(pattern, r.text, re.IGNORECASE)

    rank_matches = [m for m in matches if re.match(r'\d+[kd]$', m, re.IGNORECASE)]
    if rank_matches:
        return Counter(rank_matches).most_common(1)[0][0]

    if '-' in matches:
        return 'No Rank'

    if '?' in matches:
        return 'Unknown'

    return 'Unknown'


results = []
with httpx.Client(timeout=10.0) as client:
    for i, user in enumerate(usernames):
        try:
            rank = get_user_rank(client, user)
            results.append({'username': user, 'rank': rank})
        except Exception as e:
            results.append({'username': user, 'rank': str(e)})
        time.sleep(1.5)
        if (i + 1) % 500 == 0:
            print(f"Processed {i + 1}/{len(usernames)}")

with open(DATA / 'kgs_rank_distribution_2024.csv', 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=['username', 'rank'])
    writer.writeheader()
    for r in results:
        writer.writerow(r)

print(f"\nSaved {len(results)} entries to {DATA / 'kgs_rank_distribution_2024.csv'}")
print("Sample:")
for r in results[:10]:
    print(f"  {r['username']:20} -> {r['rank']}")
