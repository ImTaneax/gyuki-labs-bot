"""Visual identity: one palette for roles, embeds and graphics."""
COLORS = {  # taken from the Gyuki Labs logo
    "primary": 0xD52542,      # logo red
    "light": 0xF2F3F5,        # logo white (embed side bar)
    "steel": 0x6C6D75,        # neutral grey
    "surface": 0x141518,      # logo app-icon surface
    "success": 0x2ED47A,
    "warning": 0xE8A33D,
    "danger": 0xB81D36,
    "muted": 0x24252B,
}
TAGLINE = "Research. Develop. Optimize."
NAME = "Gyuki Labs"
FOOTER = "Gyuki Labs · independent project · not affiliated with Rockstar Games"
# Brand images are uploaded as message attachments (no external hosting needed).
IMAGES = {"banner": "banner.png", "icon": "icon.png", "release": "release.png"}


def color(value) -> int:
    if value is None:
        return COLORS["primary"]
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.startswith("#"):
        return int(value[1:], 16)
    return COLORS[value]
