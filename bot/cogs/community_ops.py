"""Long-running community dashboards, event reminders and private member tools."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import discord
from discord import app_commands
from discord.ext import commands,tasks
from glinfra.config import load_content
from glinfra.sanitize import sanitize
from ..app import embed
from ..logic.community_ops import PUBLIC_REPOS,DIAGNOSTICS,achievements,event_window,week_start,public_commit,coverage
from ..logic.xp import level_from_xp

log=logging.getLogger(__name__)

class CommunityOps(commands.Cog):
    def __init__(self,bot):
        self.bot=bot
        self.health={}
        self._lock=asyncio.Lock()
        self.refresh.start()
        self.reminders.start()

    def cog_unload(self):
        self.refresh.cancel()
        self.reminders.cancel()

    def channel(self,key):
        ch=self.bot.channel(key)
        if not isinstance(ch,discord.TextChannel) or ch.guild.id!=self.bot.guild_id or ch.is_nsfw():
            raise RuntimeError("Target channel unavailable")
        return ch

    async def get_state(self,key):
        row=await self.bot.db.one("SELECT value FROM feed_state WHERE key=?",key)
        return json.loads(row["value"]) if row else None

    async def put_state(self,key,value):
        await self.bot.db.run("INSERT OR REPLACE INTO feed_state(key,value) VALUES (?,?)",key,json.dumps(value))

    async def dashboard(self,key,e):
        ch=self.channel(key)
        marker="Gyuki Labs | live-dashboard-"+key+"-v1"
        e.set_footer(text=marker)
        statekey="dashboard:"+key
        mid=await self.get_state(statekey)
        async with self._lock:
            m=None
            if mid:
                try:
                    m=await ch.fetch_message(int(mid))
                except discord.NotFound:
                    pass
            if m is None:
                async for old in ch.history(limit=100):
                    if old.author.id==self.bot.user.id and len(old.embeds)==1 and old.embeds[0].footer.text==marker:
                        m=old
                        break
            if m is not None:
                if m.author.id!=self.bot.user.id or len(m.embeds)!=1 or m.embeds[0].footer.text!=marker:
                    raise RuntimeError("Dashboard identity mismatch")
                if m.embeds[0].to_dict()!=e.to_dict():
                    await m.edit(embed=e,allowed_mentions=discord.AllowedMentions.none())
            else:
                m=await ch.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
            await self.put_state(statekey,m.id)

    async def development(self):
        feeds=self.bot.get_cog("Feeds")
        if not feeds:
            raise RuntimeError("Feed service unavailable")
        e=embed("Development — public repository snapshot","Latest public commits; not a release announcement or a performance claim. Private projects are excluded.","light")
        unavailable=[]
        for repo in PUBLIC_REPOS:
            metadata=await feeds.get(f"https://api.github.com/repos/{repo}")
            if not isinstance(metadata,dict) or metadata.get("private") is not False or metadata.get("full_name","").lower()!=repo.lower():
                unavailable.append(repo)
                e.add_field(name=repo.split("/")[1],value="Source unavailable or not public.",inline=False)
                continue
            commits=await feeds.get(f"https://api.github.com/repos/{repo}/commits?per_page=5")
            if not isinstance(commits,list):
                unavailable.append(repo)
                e.add_field(name=repo.split("/")[1],value="Source temporarily unavailable.",inline=False)
                continue
            lines=[]
            for c in commits[:5]:
                link=public_commit(repo,c)
                title=sanitize(str(c.get("commit",{}).get("message","")).split("\n",1)[0])[:120]
                title=discord.utils.escape_markdown(discord.utils.escape_mentions(title))
                lines.append(f"{link} — {title}" if title else link)
            e.add_field(name=repo.split("/")[1],value="\n".join(lines)[:1024] or "No commits returned.",inline=False)
        await self.dashboard("development-progress",e)
        if unavailable:
            raise RuntimeError("One or more public sources unavailable")

    async def compatibility(self):
        rows=await self.bot.db.all("SELECT verification FROM benchmarks")
        c=coverage(rows)
        e=embed("Hardware compatibility — live evidence","Database coverage, not a guarantee of playability. No FPS averages across different settings.","light")
        for key,label in (("dev_verified","Developer verified"),("reproduced","Reproduced"),("self_reported","Self-reported"),("not_comparable","Excluded / not comparable")):
            e.add_field(name=label,value=str(c[key]),inline=True)
        e.add_field(name="Compare correctly",value="Use /benchmark list with verified_only, /benchmark compare with matching conditions and frame generation off, or /compatibility for individual evidence.",inline=False)
        await self.dashboard("hardware-compatibility",e)

    async def health_check(self):
        ops=self.bot.get_cog("Ops")
        if not ops:
            raise RuntimeError("Ops unavailable")
        ch=self.channel("bot_status")
        guild=ch.guild
        verified=self.bot.role("Verified")
        if ch.permissions_for(guild.default_role).view_channel or verified is None or ch.permissions_for(verified).view_channel:
            raise RuntimeError("Staff channel access not verified")
        if ops.backup_status=="Not checked yet" or ops.vendor_status=="Not checked yet":
            return  # Do not falsely announce recovery before initial probes finish.
        pending=await self.bot.db.one("SELECT COUNT(*) AS n FROM coin_journal WHERE status='pending'")
        reasons=[]
        if pending["n"]:
            reasons.append("Unresolved coin transactions require staff review")
        if ops.backup_status.startswith("FAILED"):
            reasons.append("Local backup failed")
        if ops.vendor_status.startswith("Not ready"):
            reasons.append("Shared economy connection not ready")
        feeds=self.bot.get_cog("Feeds")
        if feeds and any(v.startswith("FAILED") for v in feeds.health.values()):
            reasons.append("One or more external feeds failed; check /botstatus")
        if any(self.health.get(k,"").startswith("FAILED") for k in ("development","compatibility","events")):
            reasons.append("Community automation check failed; check /botstatus")
        # Only send transitions, no repeated pings or raw logs.
        previous=await self.get_state("community-health:last")
        if previous is None and not reasons:
            await self.put_state("community-health:last",[])
            return
        if previous!=reasons:
            await ch.send(embed=embed("Community health — action needed" if reasons else "Community health — recovered","\n".join(reasons) or "Previously reported conditions cleared. /botstatus for details.","warning" if reasons else "success"),allowed_mentions=discord.AllowedMentions.none())
            await self.put_state("community-health:last",reasons)

    async def isolated(self,name,fn):
        try:
            await fn()
            self.health[name]="OK"
            log.info("GYUKI_COMMUNITY_CHECK_OK %s",name)
        except Exception as exc:
            self.health[name]="FAILED ("+type(exc).__name__+")"
            log.warning("GYUKI_COMMUNITY_CHECK_FAILED %s %s",name,type(exc).__name__)

    @tasks.loop(hours=2)
    async def refresh(self):
        for name,fn in (("development",self.development),("compatibility",self.compatibility)):
            await self.isolated(name,fn)

    @refresh.before_loop
    async def wait_refresh(self):
        await self.bot.wait_until_ready()

    async def event_reminders(self):
        ch=self.channel("community-events")
        guild=ch.guild
        now=dt.datetime.now(dt.timezone.utc)
        sent=await self.get_state("event-reminders:v1") or {}
        sent={k:v for k,v in sent.items() if isinstance(v,int) and v>=int(now.timestamp())-7*86400}
        events=await guild.fetch_scheduled_events()
        delivered=0
        for event in sorted(events,key=lambda e:e.start_time)[:50]:
            if delivered>=3:
                break
            if event.status!=discord.EventStatus.scheduled or not event_window(event.start_time,now):
                continue
            # External / restricted events are intentionally not reposted.
            source=guild.get_channel(event.channel_id) if event.channel_id else None
            if not isinstance(source,(discord.VoiceChannel,discord.StageChannel)) or source.is_nsfw() or not source.permissions_for(guild.default_role).view_channel:
                continue
            if any(overwrite.view_channel is False for overwrite in source.overwrites.values()):
                continue
            stamp=int(event.start_time.timestamp())
            key=f"{event.id}:{stamp}"
            if key in sent:
                continue
            marker="Gyuki Labs | event-reminder-"+key
            already=False
            async for old in ch.history(limit=100):
                if old.author.id==self.bot.user.id and any(e.footer.text==marker for e in old.embeds):
                    already=True
                    break
            if not already:
                e=embed("Upcoming community event",f"**{discord.utils.escape_markdown(event.name[:100])}**\nStarts <t:{stamp}:R> · <t:{stamp}:F>\nJoin via the native Discord Events tab.","light")
                e.set_footer(text=marker)
                await ch.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
                delivered+=1
            sent[key]=stamp
            await self.put_state("event-reminders:v1",sent)
        await self.put_state("event-reminders:v1",sent)

    @tasks.loop(minutes=15)
    async def reminders(self):
        await self.isolated("events",self.event_reminders)
        await self.isolated("health",self.health_check)

    @reminders.before_loop
    async def wait_reminders(self):
        await self.bot.wait_until_ready()

    @app_commands.command(name="diagnose",description="Guided troubleshooting based on documented project fixes")
    @app_commands.choices(problem=[app_commands.Choice(name=k.title(),value=k) for k in DIAGNOSTICS])
    @app_commands.checks.cooldown(2,30)
    async def diagnose(self,i:discord.Interaction,problem:app_commands.Choice[str]):
        if i.guild_id!=self.bot.guild_id:
            return await i.response.send_message("Use this in Gyuki Labs.",ephemeral=True)
        await i.response.defer(ephemeral=True)
        faq={e["key"]:e for e in load_content("faq.yaml")["entries"]}
        e=embed("Guided troubleshooting","Documented checks, not a diagnosis of your machine. Use /submit-log for private log analysis or /ticket open for help.","light")
        for key in DIAGNOSTICS[problem.value]:
            item=faq[key]
            e.add_field(name=item["q"][:256],value=item["a"][:1024],inline=False)
        await i.followup.send(embed=e,ephemeral=True)

    @app_commands.command(name="achievements",description="Your non-monetary community milestones")
    @app_commands.checks.cooldown(1,10)
    async def achievement_list(self,i:discord.Interaction):
        if i.guild_id!=self.bot.guild_id:
            return await i.response.send_message("Use this in Gyuki Labs.",ephemeral=True)
        await i.response.defer(ephemeral=True)
        u=await self.bot.db.user(i.user.id)
        verified=await self.bot.db.one("SELECT COUNT(*) AS n FROM benchmarks WHERE user_id=? AND verification IN ('dev_verified','reproduced')",i.user.id)
        helpers=await self.bot.db.one("SELECT COUNT(DISTINCT giver) AS n FROM thanks WHERE receiver=?",i.user.id)
        data=achievements(level_from_xp(u["xp"])[0],verified["n"],helpers["n"])
        e=embed("Community achievements","\n".join(f"{'Unlocked' if c>=t else 'Progress'} · **{name}** — {min(c,t)}/{t}" for name,c,t in data),"light")
        e.set_footer(text="Recognition only — no coins, prizes or access permissions.")
        await i.followup.send(embed=e,ephemeral=True)

    @app_commands.command(name="challenge",description="Optional weekly testing objective and your progress")
    @app_commands.checks.cooldown(1,10)
    async def challenge(self,i:discord.Interaction):
        if i.guild_id!=self.bot.guild_id:
            return await i.response.send_message("Use this in Gyuki Labs.",ephemeral=True)
        await i.response.defer(ephemeral=True)
        start=week_start(dt.datetime.now(dt.timezone.utc))
        row=await self.bot.db.one("SELECT COUNT(*) AS n FROM benchmarks WHERE user_id=? AND created_at>=? AND verification IN ('dev_verified','reproduced')",i.user.id,start)
        await i.followup.send(embed=embed("Weekly testing objective",f"Submit one reproducible benchmark using /benchmark submit, then have the result reviewed by the team.\nProgress: **{min(row['n'],1)}/1** verified submissions since {start} UTC.\nOptional; no coins, prizes, streaks or penalty.","light"),ephemeral=True)

    async def suggestion(self,i):
        parent=self.bot.channel("suggestions")
        thread=i.channel
        if i.guild_id!=self.bot.guild_id or not isinstance(thread,discord.Thread) or parent is None or thread.parent_id!=parent.id:
            return None
        m=thread.starter_message or await thread.fetch_message(thread.id)
        if m.author.id!=self.bot.user.id or len(m.embeds)!=1 or m.embeds[0].footer.text!="Gyuki Labs | managed-suggestion-v1":
            return None
        return m

    async def vote_counts(self,mid):
        rows=await self.bot.db.all("SELECT vote,COUNT(*) AS n FROM suggestion_votes WHERE message_id=? GROUP BY vote",mid)
        return {r["vote"]:r["n"] for r in rows}

    @app_commands.command(name="suggest-vote",description="Cast, change or remove your vote on this suggestion")
    @app_commands.choices(vote=[app_commands.Choice(name="Support",value="yes"),app_commands.Choice(name="Oppose",value="no"),app_commands.Choice(name="Remove",value="remove")])
    @app_commands.checks.cooldown(1,5)
    async def vote(self,i:discord.Interaction,vote:app_commands.Choice[str]):
        await i.response.defer(ephemeral=True)
        m=await self.suggestion(i)
        if m is None:
            return await i.followup.send("Use this inside a managed suggestion post.",ephemeral=True)
        status=next((f.value for f in m.embeds[0].fields if f.name=="Status"),"")
        if status not in {"Open","Reviewing","Planned"} and vote.value!="remove":
            return await i.followup.send("Voting is closed for this suggestion.",ephemeral=True)
        if vote.value=="remove":
            await self.bot.db.run("DELETE FROM suggestion_votes WHERE message_id=? AND user_id=?",m.id,i.user.id)
        else:
            await self.bot.db.run("INSERT OR REPLACE INTO suggestion_votes VALUES (?,?,?)",m.id,i.user.id,vote.value)
        counts=await self.vote_counts(m.id)
        await i.followup.send(f"Vote saved. Support: {counts.get('yes',0)} · Oppose: {counts.get('no',0)}. One counted vote per member.",ephemeral=True)

    @app_commands.command(name="suggest-results",description="Show counted votes and status of this suggestion")
    @app_commands.checks.cooldown(1,5)
    async def results(self,i:discord.Interaction):
        await i.response.defer(ephemeral=True)
        m=await self.suggestion(i)
        if m is None:
            return await i.followup.send("Use this inside a managed suggestion post.",ephemeral=True)
        counts=await self.vote_counts(m.id)
        status=next((f.value for f in m.embeds[0].fields if f.name=="Status"),"Unknown")
        await i.followup.send(f"Status: **{status}** · Support: {counts.get('yes',0)} · Oppose: {counts.get('no',0)}. Only /suggest-vote votes count.",ephemeral=True)

async def setup(bot):
    await bot.add_cog(CommunityOps(bot))
