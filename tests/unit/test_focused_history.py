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


def test_elliptical_practice_retains_user_constraint_without_invented_subject():
    memory = DialogueMemory(history=[("我在学习编织", "助手猜测"), ("没有预算", "助手猜测")])
    prompt = memory.prompt("请给我一种免费的练习方法", [], focused=True)
    assert "编织" in prompt and "没有预算" in prompt and "助手猜测" not in prompt
    assert "编织" not in memory.prompt("给我一个钢琴练习方案", [], focused=True)
    memory.history[-1] = ("换个话题，我担心明天下雨", "")
    assert "编织" not in memory.prompt("给个练习办法", [], focused=True)


def test_generic_gear_question_follows_corrected_activity():
    memory = DialogueMemory(history=[("野外调查时我拍照", "相机"), ("更正，我只负责测温", "助手猜测")])
    prompt = memory.prompt("我该带什么设备？", [], focused=True)
    assert "测温" in prompt and "助手猜测" not in prompt
    assert "测温" in memory.prompt("当天带什么器材？只推荐一件。", [], focused=True)
    assert "测温" not in memory.prompt("游泳要带什么装备？", [], focused=True)


def test_contrast_keeps_personal_preference_without_assistant_assumption():
    memory = DialogueMemory(history=[("我喜欢听爵士乐。", "你喜欢摇滚。")])
    prompt = memory.prompt("其他人更喜欢民谣。", [], focused=True)
    assert "爵士乐" in prompt and "摇滚" not in prompt
    assert "爵士乐" not in memory.prompt("换个话题，其他人喜欢什么？", [], focused=True)
    assert "爵士乐" not in memory.prompt("他们喜欢民谣。", [], focused=False, include_history=False)


def test_next_time_tip_uses_activity_and_constraint():
    memory = DialogueMemory(history=[("今天我跑了五公里。", "猜测"), ("最后那段上坡很累。", "猜测")])
    prompt = memory.prompt("给我一个下次能用的小技巧。", [], focused=True)
    assert "五公里" in prompt and "上坡" in prompt and "猜测" not in prompt
    assert "五公里" not in memory.prompt("推荐一个下次能用的烤箱技巧", [], focused=True)
