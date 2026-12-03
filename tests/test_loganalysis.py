from bot.logic.loganalysis import analyse, decode

GOOD = """victory        0.1.0 (victory.exe SHA-256 %s)
settings       70 of the measured defaults applied (NVIDIA GeForce RTX 3050 Laptop GPU, VRAM 4096 MiB; DLSS Balanced); VICTORY_DEFAULTS=0 turns them off
console        Xbox Series S
shader index   25812 containers from 1203 files indexed, 2 s
""" % ("ab" * 32)


def test_healthy_log():
    r = analyse(GOOD)
    assert r.observations["build"] == "0.1.0"
    assert r.observations["gpu"].startswith("NVIDIA GeForce RTX 3050")
    assert r.observations["vram_mib"] == 4096
    assert r.problems == [] and r.causes == []


def test_known_problems_map_to_faq():
    log = ("victory        0.1.0 (victory.exe SHA-256 %s)\n" % ("cd" * 32) +
           "console        Xbox Series X\n"
           "memory         WARNING: only 3.2 GB of commit left (RAM + pagefile).\n"
           "shader index   none in the cache: indexing the title's shaders once (no translation) ...\n")
    r = analyse(log)
    keys = [k for k, _ in r.causes]
    assert set(keys) == {"memory-warning", "which-build", "shader-index-missing" if False else "first-start-slow"}
    assert any("Low commit memory" in p for p in r.problems)


def test_device_removed_needs_human_and_privacy():
    log = GOOD + "2026-12-01T10:00:00Z ERROR victory_gpu::host: device-removed data; none\n" \
                 r"C:\Users\Steven\Games\log" + "\n"
    r = analyse(log)
    assert any("device removed" in p for p in r.problems)
    assert r.needs_human
    assert "user names in file paths" in r.privacy
    assert r.top_errors and r.top_errors[0][1] == 1


def test_garbage_is_safe():
    r = analyse(decode(b"\xff\xfe" + "hello".encode("utf-16-le")))
    assert any("No victory.exe header" in p for p in r.problems)
    r = analyse("x" * 10 + "\n" * 5)
    assert r.lines == 5


def test_public_summary_never_echoes_arbitrary_log_text():
    from bot.cogs.logs import report_embed
    secret="private-name@example.com"
    raw=GOOD+f"ERROR token={secret}\nthread 'private' panicked at {secret}\nshader index {secret}\n"
    report=analyse(raw)
    assert secret not in str(report.top_errors)
    assert secret not in str(report.problems)
    assert secret not in str(report_embed(report,"submitted log",shared=True).to_dict())
    assert report.privacy
