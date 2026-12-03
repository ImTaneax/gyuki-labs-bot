# Lab Workshop v1

Non-wagering progression, distinct from existing VP and UnbelievaBoat. Earn LC from three fixed jobs per UTC day (100 base each) or a number puzzle (150 LC once per day; three attempts). Nine permanent hardware upgrades: GPU/CPU/SSD, three tiers each at 300/900/2400 LC; matching job bonus +15/+35/+60, highest tier only. No chance modifiers, wagers, real value, trades, paid privileges, or conversion. No missed-day penalty.

Commands: /lab help, work, puzzle, shop, buy, inventory, leaderboard. Existing VP badges and UnbelievaBoat balances remain separate. Existing SQLite file is extended additively; back up persistent data before redeploy. /forgetme deletes workshop data. Transactions use an independent SQLite connection and BEGIN IMMEDIATE; cap prevents repeat farming. Unit tests cover concurrent jobs, purchases, puzzles, and deletion. The host's existing data must be retained on redeploy; no fresh instance.

Deployment: free FadeHost requires manual Redeploy (pull latest) after a successful CI. Confirm ready, /lab help, /lab inventory, and /lab work as an authorized test member. No automatic host deployment or live command test claimed.

## Offline income
Six additional assets, two exclusive upgrade lines (compute and storage), purchased with LC. Rates: compute 3/7/14 LC/hour, storage 2/5/10 LC/hour; prices 600/1800/5000 and 450/1350/4000 LC. Max 24 LC/hour total, up to 168 hours per settlement. No compounding, chance, VP conversion, transfers or real-money value. Fractional accrual preserved, upgrades settle at previous rates, concurrent claims serialized; timestamps persisted, clock rollback cannot double-pay. /lab collect and other Lab actions settle automatically. 
