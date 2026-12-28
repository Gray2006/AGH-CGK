import pytest

from agh_cgk.user_relation.continuity import observe_topic
from agh_cgk.user_relation.initiative import controls, infer_event


def test_stop():
    assert controls("我希望以后别再主动联系我")[0]


def test_mute():
    assert controls("我希望以后别再问面试")[1] == {"interview"}


@pytest.mark.parametrize("msg", ["我明天要面试，但也可能取消", "我明天要面试，不过还没最终确定"])
def test_event(msg):
    assert infer_event(msg, 0, 0) is None


@pytest.mark.parametrize(
    "msg,expected",
    [
        ("我和朋友吵架了，我很难过", "hurt"),
        ("我和家人团聚了，我很开心", "joy"),
        ("同事抢了我的功劳，我很生气", "anger"),
    ],
)
def test_scene(msg, expected):
    assert [x["scene"] for x in observe_topic({}, msg, 1).values()] == [expected]
