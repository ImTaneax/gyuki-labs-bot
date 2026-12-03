"""Public command allowlist and shared guidance. Never advertise staff commands."""
PUBLIC = {
    "Project and releases": {
        "help": "This command reference", "latest": "Latest stable release",
        "release": "Look up a release tag", "changelog": "Recent changes",
        "roadmap": "Planned work", "status": "Measured project progress",
        "github": "Official repository and downloads", "buildwatch": "Third-party build ranking",
    },
    "Support and safety": {
        "faq": "Confirmed answers", "knownissues": "Known problems",
        "shaderhelp": "Shader preparation", "support": "Support options",
        "ticket open": "Open a private ticket", "ticket close": "Close an authorized ticket",
        "bugreport": "Structured bug report", "submit-log": "Analyze TXT/LOG output",
        "ask": "Search verified project guidance", "report": "Private member report",
        "appeal": "Appeal your own case", "suggest": "Suggest an improvement",
    },
    "Hardware and testing": {
        "benchmark submit": "Submit a self-reported result", "benchmark list": "Search results", "benchmark compare": "Compare verified non-FG runs under matching settings",
        "compatibility": "Hardware overview", "hardware": "Choose hardware, language and notification roles",
        "tester": "Apply for Beta Tester",
    },
    "Community": {
        "profile": "XP, points and badges", "rank": "Your XP rank",
        "leaderboard": "XP or VP ranking", "thanks": "Recognize a helpful member",
        "privacy": "Data use", "forgetme": "Delete your profile after confirmation",
        "ping": "Check bot responsiveness", "events": "Upcoming scheduled server events",
    },
    "Arcade and workshop": {
        "daily": "Free VP", "balance": "VP balance", "shop": "VP cosmetic badges",
        "buy": "Unlock a VP badge", "trivia": "Answer a quiz",
        "tictactoe": "Challenge a member", "connect4": "Four-in-a-row game",
        "coinflip": "Coin toss without a wager", "dice": "Roll dice without a wager",
        "lab help": "Workshop rules", "lab work": "Fixed-reward jobs",
        "lab puzzle": "Solve a number sequence", "lab shop": "Functional hardware upgrades",
        "lab buy": "Buy an upgrade", "lab inventory": "LC balance and equipment",
        "lab leaderboard": "Lifetime LC ranking", "lab collect": "Collect fixed offline income",
    },
}
WORKSHOP = (
    "Lab Credits (LC) are separate from VP and UnbelievaBoat coins. "
    "Complete up to three fixed-reward jobs per UTC day with /lab work, "
    "or solve a number sequence with /lab puzzle. /lab shop shows nine GPU, CPU and SSD upgrades and six passive income assets; "
    "/lab buy unlocks tiers in order. /lab inventory shows your gear and limits. "
    "/lab leaderboard ranks lifetime earned LC. /lab collect settles fixed hourly LC (max 117/hour, up to 7 days); gear increases matching job rewards. "
    "No wagering, transfer, cash value, paid access or real prizes. /lab help explains the rules."
)


def guide_fields(command_names):
    """Build bounded, registry-filtered public fields (not a permission grant)."""
    fields = []
    for group, entries in PUBLIC.items():
        lines = [f"/{n} — {desc}" for n, desc in entries.items() if n in command_names]
        if lines:
            value = "\n".join(lines)
            if len(value) > 1024:
                raise ValueError(f"Guide field too long: {group}")
            fields.append((group, value))
    return fields
