# Verified role recovery

The native Discord Rules Screening feature must be enabled. Existing humans with completed screening (pending=false) receive the existing ordinary Verified role through a startup and ten-minute reconciliation; pending humans and bots are skipped. New join and pending-to-completed events use the same guarded assignment with fresh REST readback. The role must already exist, be unique, have zero guild privileges, be below the bot's top role, and grant no view of protected staff/ticket channels. No role is created, elevated or removed.

Discord's pending=false means screening is not outstanding; it is not proof of an explicit historical acceptance event. Review other bots' autoroles and pre-join onboarding role grants, which may bypass native screening; move role grants after join where necessary. Verify with a fresh ordinary-member session. Public default channels may remain visible before screening (Discord requires accessible onboarding channels), while native screening restricts participation. This implementation does not rewrite channel permission overwrites.

No second gateway, new host or paid service. Deployment, Manage Roles, screening feature and member readback must be verified before claiming live success. Staff can stop automatic assignments by disabling the cog in a reviewed release; manual removal alone will be reconciled.
