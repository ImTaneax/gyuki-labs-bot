from bot.logic.knowledge import best_faq, gpu_status
from glinfra.config import load_content

FAQ = load_content("faq.yaml")["entries"]
KNOWN = load_content("known_issues.yaml")["entries"]


def keys(q):
    return [h.get("key") for h in best_faq(q, FAQ, KNOWN)]


def test_common_questions_hit_the_right_entry():
    assert "first-start-slow" in keys("Why am I getting a black screen on first start?")
    assert "missing-heads" in keys("Why are faces and heads missing?")
    assert "memory-warning" in keys("what does memory WARNING mean")
    assert "fps-30" in keys("when will it reach 30 fps?")
    assert "game-files" in keys("where do I get the game files")


def test_unknown_question_returns_nothing():
    assert keys("Can I bake a cake with my toaster?") == []


def test_gpu_status_from_real_data_only():
    assert gpu_status("Does it work on my RTX 3050 laptop?", [])[0] == "confirmed"
    assert gpu_status("Does this work on an RTX 2050?", [])[0] == "untested"
    rows = [{"gpu": "RTX 2050 Laptop", "avg_fps": 6.0, "verification": "self_reported"}]
    st, text = gpu_status("Does this work on an RTX 2050?", rows)
    assert st == "community" and "6 fps" in text
    assert gpu_status("Why is my fps low?", rows) is None


def test_gpu_models_not_pooled_across_vendors_or_configs():
    rows=[{"gpu":"RX 3050","avg_fps":99,"verification":"dev_verified"},{"gpu":"RTX 2050 Laptop","avg_fps":6,"verification":"self_reported"},{"gpu":"RTX 2050 Laptop","avg_fps":12,"verification":"self_reported"}]
    status,text=gpu_status("RTX 2050 laptop",rows)
    assert status=="community" and "2 result(s)" in text and "median" not in text
    assert gpu_status("RTX 3050 desktop",rows)[0]=="untested"
