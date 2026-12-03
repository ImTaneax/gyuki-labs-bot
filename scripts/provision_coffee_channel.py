#!/usr/bin/env python3
"""Scoped provision of the owner-approved public support channel only."""
import argparse
import os
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from glinfra import config, embeds
from glinfra.permissions import FLAGS, to_bits
from glinfra.discord_rest import DiscordREST
from glinfra.provision.engine import Provisioner

NAME="buy-me-a-coffee"
URL="https://buymeacoffee.com/stevenkalkk"
WRITE=to_bits(["send_messages","send_messages_in_threads","create_public_threads",
               "create_private_threads","add_reactions","send_polls","use_application_commands",
               "use_external_apps","send_voice_messages"])
READ=to_bits(["view_channel","read_message_history"])

def one(seq,label):
    if len(seq)!=1:
        raise RuntimeError("expected exactly one "+label)
    return seq[0]

def check_permissions(ch,gid,bot):
    ow=ch.get("permission_overwrites",[])
    e=one([x for x in ow if x["id"]==gid and int(x["type"])==0],"everyone overwrite")
    if int(e["allow"]) & READ != READ or int(e["deny"]) & WRITE != WRITE:
        raise RuntimeError("public read-only permission check failed")
    for x in ow:
        if x["id"] not in (gid,bot) and (int(x["allow"])&WRITE or int(x["deny"])&READ):
            raise RuntimeError("unexpected exception to read-only channel")
    b=one([x for x in ow if x["id"]==bot and int(x["type"])==1],"bot overwrite")
    if int(b["allow"]) & (READ|FLAGS["send_messages"]|FLAGS["embed_links"]) != (READ|FLAGS["send_messages"]|FLAGS["embed_links"]):
        raise RuntimeError("bot message permission missing")

def scoped(cfg,api,gid,dry,backup=None):
    p=Provisioner(cfg,api,gid,dry_run=dry,backup_dir=backup)
    p.load_state()
    if p.guild.get("name")!="Gyuki Labs":
        raise RuntimeError("wrong guild")
    spec=cfg.channel(NAME)
    if not spec or spec.type!="text" or URL not in spec.topic:
        raise RuntimeError("support config missing")
    anchor=one([c for c in p.channels if config.base_name(c["name"])=="official-links" and c["type"]==0],"official-links")
    parent=one([c for c in p.channels if c["id"]==anchor["parent_id"] and c["type"]==4],"information category")
    existing=[c for c in p.channels if config.base_name(c["name"])==NAME]
    if len(existing)>1 or any(c["type"]!=0 or c.get("parent_id")!=parent["id"] for c in existing):
        raise RuntimeError("existing conflicting channel; no writes")
    if existing:
        # Never overwrite unknown access exceptions or an unrelated existing channel.
        if URL not in (existing[0].get("topic") or ""):
            raise RuntimeError("existing channel is not managed by this task")
        if any(x["id"] not in (gid,p.me["id"]) for x in existing[0].get("permission_overwrites",[])):
            raise RuntimeError("unexpected access exception; no writes")
    p._sync_one(spec,parent["id"])
    cid=p.channel_id(NAME)
    # Reuse the normal provisioner's message renderer and idempotent marker.
    selected=one([s for s in p.message_specs() if s["channel"]==NAME],"support message spec")
    p.message_specs=lambda:[selected]
    p.sync_messages()
    # Move only the new channel immediately after official-links. Do not reorder
    # any other channels or synchronize category permissions.
    siblings=sorted([c for c in p.channels if c.get("parent_id")==parent["id"] and c["type"]==0 and c["id"]!=cid],key=lambda c:(c.get("position",0),int(c["id"])))
    desired=next((c["position"] for c in siblings if c["id"]==anchor["id"]),0)+1
    current=next(c for c in p.channels if c["id"]==cid)
    if current.get("position")!=desired:
        p._write("PATCH",f"/guilds/{gid}/channels",[{"id":cid,"position":desired} ],kind="update",target=NAME,detail="after official-links")
    if dry:
        if p.report.warnings:
            raise RuntimeError("dry run warnings")
        for a in p.report.writes: print("PLAN",a.kind,a.target,a.detail)
        return
    channels=api.request("GET",f"/guilds/{gid}/channels")
    ch=one([c for c in channels if config.base_name(c["name"])==NAME],"support channel")
    if ch.get("parent_id")!=parent["id"] or ch.get("topic")!=spec.topic or ch["type"]!=0:
        raise RuntimeError("channel readback mismatch")
    check_permissions(ch,gid,p.me["id"])
    history=api.request("GET",f"/channels/{cid}/messages",params={"limit":50})
    matches=[m for m in history if m.get("author",{}).get("id")==p.me["id"] and (embeds.find_marker(m) or (None,))[0]=="intro-"+NAME]
    msg=one(matches,"managed support message")
    if not any(URL in e.get("description","") for e in msg.get("embeds",[])):
        raise RuntimeError("support message link mismatch")
    ordered=sorted([c for c in channels if c.get("parent_id")==parent["id"] and c["type"]==0],key=lambda c:(c.get("position",0),int(c["id"])))
    ids=[c["id"] for c in ordered]
    if ids.index(cid)!=ids.index(anchor["id"])+1:
        raise RuntimeError("channel not directly after official-links")
    if [x for x in ids if x!=cid]!=[c["id"] for c in siblings]:
        raise RuntimeError("unrelated sibling order changed")
    print("COFFEE_VERIFIED",f"https://discord.com/channels/{gid}/{cid}",f"message={msg['id']}","public_read=true member_write=false position=after_official_links")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    gid=os.environ["DISCORD_GUILD_ID"]
    api=DiscordREST(os.environ["DISCORD_BOT_TOKEN"],max_retries=0)
    try:
        cfg=config.load()
        scoped(cfg,api,gid,True)
        if args.apply:
            scoped(cfg,api,gid,False,Path(os.environ.get("RUNNER_TEMP","."))/"coffee-provision-backup")
    finally:
        api.close()

if __name__=="__main__":
    main()
