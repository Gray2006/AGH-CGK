from agh_cgk.user_relation.adaptation import DialogueMemory


def test_focus_retains_correction_without_old_assistant_guesses():
    memory = DialogueMemory(history=[("陶艺课原定周一", "猜测在东区"), ("改到周三", "猜测在西区")])
    query = "哪天上课？"
    prompt = memory.prompt(query, [], focused=True)
    assert "陶艺课" in prompt and "改到周三" in prompt and "猜测" not in prompt
    assert memory.prompt(query, [], focused=True, include_history=False) == query
    assert memory.prompt("哪里可以买菜？", [], focused=True) == "哪里可以买菜？"


def test_preference_followup_respects_topic_boundary_and_alias_filter():
    memory = DialogueMemory(history=[("我更喜欢攀岩", "猜测"), ("别人都去游泳", "猜测")])
    query = "根据我的兴趣推荐个活动"
    prompt = memory.prompt(query, [], focused=True)
    assert "攀岩" in prompt and "猜测" not in prompt
    assert "攀岩" not in memory.prompt("换个话题，" + query, [], focused=True)
    memory.prefs.aliases["攀岩"] = "一个代称"
    assert "攀岩" not in memory.prompt(query, [], focused=True)
