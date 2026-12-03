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
        "ask": "Search verified project guidance", "diagnose": "Guided troubleshooting", "report": "Private member report",
        "appeal": "Appeal your own case", "suggest": "Suggest an improvement",
    },
    "Hardware and testing": {
        "benchmark submit": "Submit a self-reported result", "benchmark list": "Search results", "benchmark compare": "Compare verified non-FG runs under matching settings",
        "compatibility": "Hardware overview", "hardware": "Choose hardware, language and notification roles",
        "tester": "Apply for Beta Tester",
    },
    "Community": {
        "profile": "XP and badges", "rank": "Your XP rank",
        "leaderboard": "XP ranking", "thanks": "Recognize a helpful member",
        "privacy": "Data use", "forgetme": "Delete your profile after confirmation",
        "achievements": "Community milestones", "challenge": "Optional weekly testing objective", "suggest-vote": "Vote once on a suggestion", "suggest-results": "Show suggestion status and votes",
        "ping": "Check bot responsiveness", "events": "Upcoming scheduled server events",
    },
    "Arcade and workshop": {
        "trivia": "Answer a quiz",
        "tictactoe": "Challenge a member", "connect4": "Four-in-a-row game",
        "coinflip": "Coin toss without a wager", "dice": "Roll dice without a wager",
        "lab help": "Workshop rules", "lab work": "Fixed-reward jobs",
        "lab puzzle": "Solve a number sequence", "lab shop": "Functional hardware upgrades",
        "lab buy": "Where to buy hardware in the shared store", "lab inventory": "Synchronize shared hardware",
        "lab leaderboard": "Workshop activity", "lab collect": "Collect fixed offline income", "lab migrate": "Transfer legacy local balances once",
    },
}
WORKSHOP = (
    "One spendable currency: UnbelievaBoat coins. Use its /item store and /item buy for purchases. "
    "Old balances migrate on first shared action (/lab migrate also works); /lab work and /lab puzzle earn shared coins. "
    "/lab inventory synchronizes hardware, /lab collect settles offline income (max 282/hour, up to 7 days). "
    "New assets begin accruing when first synchronized. /lab shop explains prices, /lab leaderboard shows lifetime activity, not a balance. "
    "No real-money value, paid access, prizes or changes to casino odds. Shared features require the vendor connection and published catalog."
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
