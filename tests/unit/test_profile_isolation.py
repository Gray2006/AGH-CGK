"""Interleaved offline prompt probes across independent profile restarts."""

from test_long_term_continuity import chat


def test_interleaved_profile_cadence_and_humor(tmp_path):
    profiles = {
        "brief": ("以后可以偶尔开玩笑。", "去走走，吹吹风。"),
        "flowing": ("以后别开玩笑。", "我喜欢在春暖花开的时候一个人去海边散步，也会在微风中坐下来看一本有趣的小说。"),
        "control": ("你好。", "今天出门了。"),
    }
    for session in range(4):
        for name, (preference, message) in profiles.items():
            path = str(tmp_path / f"{name}.json")
            rel = chat()
            if session:
                assert rel.load_state(path)["loaded"]
            else:
                rel.converse(user_message=preference, reply_text="明白。")
            rel.converse(user_message=message, reply_text="好的。")
            rel.persist_state(path)

            probe = chat("周末可以散散步。")
            assert probe.load_state(path)["loaded"]
            probe.converse(user_message="聊聊周末吧", learn_unknown=False)
            system = probe.ctx.llm.calls[-1]["system"]
            assert ("偶尔幽默" in system) == (name == "brief")
            assert ("不要开玩笑" in system) == (name == "flowing")
            assert ("用短句" in system) == (session >= 2 and name == "brief")
            assert ("完整句" in system) == (session >= 2 and name == "flowing")
