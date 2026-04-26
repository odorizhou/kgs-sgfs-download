import httpx
import re
from collections import Counter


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


test_users = ['hopeful', 'abex', 'gomancer', 'action1', 'Accounting',
              'abcdoo1', 'blurgle', 'kusatori', 'ZoomBee2', 'BJames']

print(f"{'User':<16} {'Rank'}")
print("-" * 30)

with httpx.Client(timeout=15.0) as client:
    for user in test_users:
        rank = get_user_rank(client, user)
        print(f"{user:<16} {rank}")
