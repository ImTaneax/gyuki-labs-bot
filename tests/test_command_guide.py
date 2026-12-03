from bot.logic.command_guide import PUBLIC, WORKSHOP, guide_fields

def test_public_reference_filters_and_bounds():
    names = {name for entries in PUBLIC.values() for name in entries}
    fields = guide_fields(names | {"clear", "botstatus", "feedsync", "ticket panel"})
    rendered = "\n".join(value for _, value in fields)
    assert "/lab inventory" in rendered and "/ping" in rendered
    assert "/clear" not in rendered and "/feedsync" not in rendered
    assert "/submit-log" in rendered and "/forgetme" in rendered
    assert all(len(value) <= 1024 for _, value in fields)
    assert len(rendered) < 5500 and len(WORKSHOP) < 1024
    assert guide_fields({"help"}) == [("Project and releases", "/help — This command reference")]
