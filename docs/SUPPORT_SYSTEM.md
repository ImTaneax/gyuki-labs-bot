# Support system

1. `/ask <question>` — automated answer from FAQ, known issues and benchmark data, with status labels
   (confirmed / community-reported / verified / not tested / known issue). No match → tells the member to open a ticket.
2. `/submit-log <file>` — .txt/.log ≤ 8 MB, analysed in memory: build, SHA-256, GPU, VRAM, profile, shader index,
   memory warnings, device removed, OOM, panics, frequent errors; documented fixes only; privacy warning; raw log discarded.
3. `/bugreport <category>` — form → forum post in #bug-reports with status tags
   (Open, Waiting for information, Investigating, Reproduced, Fix in development, Fixed, Closed) → `/bugstatus`.
4. `/ticket open` or the panel in #create-ticket — 11 categories, private thread, support role pinged, Claim/Close
   buttons, `/ticket status`, max 2 open tickets per member, log of closed tickets (metadata only).
5. `/appeal <case>` for moderation decisions (moderators decide with buttons).

Knowledge sources: `config/content/faq.yaml`, `known_issues.yaml`, `troubleshooting.yaml`, `project_status.yaml`.
Add confirmed solutions there and run the provisioner; the bot reads them live.
