import httpx
import time
import re
import csv
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

DATA = Path(__file__).resolve().parent.parent / "data"

with open(DATA / 'results.md', 'r') as f:
    lines = f.readlines()

usernames = set()
for line in lines[1:]:
    parts = [p.strip() for p in re.split(r'\|', line.strip()) if p.strip()]
    if len(parts) >= 7:
        usernames.add(parts[0])

print(f"Loaded {len(usernames)} users")


def fetch_single(user):
    try:
        url = f'https://gokgs.com/gameArchives.jsp?user={user}'
        with httpx.Client(timeout=10.0) as client:
            r = client.get(url, headers={'User-Agent': 'Mozilla/5.0'})

        if 'Sorry' in r.text:
            return user, 'No Games'

        escaped = re.escape(user)
        pattern = rf'>{escaped}\s*\[([^\]]*)\]<'
        matches = re.findall(pattern, r.text, re.IGNORECASE)

        rank_matches = [m for m in matches if re.match(r'\d+[kd]$', m, re.IGNORECASE)]
        if rank_matches:
            return user, Counter(rank_matches).most_common(1)[0][0]

        if '-' in matches:
            return user, 'No Rank'

        if '?' in matches:
            return user, 'Unknown'

        return user, 'Unknown'
    except Exception as e:
        return user, str(e)


results = []

batch_size = 50
for i in range(0, len(usernames), batch_size):
    batch = list(usernames)[i:i + batch_size]
    print(f"Processing batch {i // batch_size + 1}/{(len(usernames) - 1) // batch_size + 1}...")

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(fetch_single, user): user for user in batch}
        for fut in as_completed(futures):
            user, rank = fut.result()
            results.append({'username': user, 'rank': rank})

    time.sleep(30)

with open(DATA / 'kgs_rank_distribution_2024.csv', 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=['username', 'rank'])
    writer.writeheader()
    for r in results:
        writer.writerow(r)

print(f"\nSaved {len(results)} entries to {DATA / 'kgs_rank_distribution_2024.csv'}")

rank_counts = Counter(r['rank'] for r in results)
print("\nRank distribution:")
for rank, count in sorted(rank_counts.items(), key=lambda x: -x[1]):
    print(f"  {rank:10} : {count:4}")
