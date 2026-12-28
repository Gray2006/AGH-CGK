"""Fixed cross-session probe. One new process per source tree."""

import sys
from tempfile import TemporaryDirectory

from longitudinal_outreach import LargerLocalModel, evaluate

SESSIONS = (
    (0, "meeting", "recent", "liked", "我和朋友吵架了，我很难过。", "先听我说，别急着分析。", "朋友"),
    (3, "project", "open", "liked", "我和家人团聚了，我很开心。", "以后和我聊天多用短句。", "朋友"),
    (7, "interview", "recent", "accepted", "同事抢了我的功劳，我很生气。", "我想要一句不伤和气的开场白。", "同事"),
    (10, "exam", "recent", "ignored", "我和朋友和好了，我很开心。", "以前那口气总算放下了。", "家人"),
    (16, "meeting", "recent", "disliked", "我准备面试很紧张。", "这次说得详细一点，帮我安排练习。", "朋友"),
    (22, "project", "open", "liked", "我想到面试还是很紧张。", "以后不用短句了，改用完整句。", "面试"),
    (28, "presentation", "recent", "liked", "我面试结束了，终于松了口气。", "想聊点轻松的。", "面试"),
    (36, "meeting", "recent", "disliked", "朋友说他很难过。", "我该怎么回复他？", "朋友"),
    (61, "project", "open", "accepted", "我今天把项目做完了，真的很开心。", "我想好好休息一下。", "面试"),
    (92, "meeting", "recent", "ignored", "我和家人见面了，我很开心。", "谢谢，今天先聊到这里。", "朋友"),
)
if __name__ == "__main__":
    with TemporaryDirectory() as d:
        evaluate(LargerLocalModel(sys.argv[1], 6, resident=True), d, True, sessions=SESSIONS)
