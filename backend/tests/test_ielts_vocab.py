"""场景词汇表的内容契约。

来源是机构册子（PDF 按版面坐标还原），这类数据最容易出的错是
「分组错位」和「水印混进词条」，所以断言集中在结构与清洁度上。
"""

import re

import pytest

from app.api.ielts_routes import load_vocab

CJK = re.compile(r"[\u4e00-\u9fff]")
LATIN = re.compile(r"[A-Za-z]")


@pytest.fixture(scope="module")
def vocab():
    return load_vocab()


def _items(vocab):
    return [i for s in vocab["scenes"] for t in s["themes"] for i in t["items"]]


def test_has_two_scenarios_and_enough_words(vocab):
    scenes = {s["key"] for s in vocab["scenes"]}
    # 生存场景 / 学术场景，缺一个说明解析时把大标题当成小节了
    assert {"survival-scenario", "academic-scenario"} <= scenes
    assert len(_items(vocab)) >= 800


def test_every_item_is_a_clean_pair(vocab):
    for item in _items(vocab):
        en, zh = item["en"], item["zh"]
        assert LATIN.search(en), en
        assert CJK.search(zh), (en, zh)
        # 词条不是句子：超过 8 个词基本是把释义或例句粘进来了
        assert len(en.split()) <= 8, en


def test_no_watermark_or_page_numbers(vocab):
    bad = re.compile(r"koolearn|新东方|APP|www\.|http", re.I)
    for item in _items(vocab):
        assert not bad.search(item["en"]), item["en"]
        assert not bad.search(item["zh"]), item["zh"]


def test_grouping_is_not_shifted(vocab):
    """分组错位是这份数据最典型的翻车方式。

    早期按文字顺序解析时，「房东 / 租客」被归到「费用」下面。
    这里锁三个已知归属，任何解析方式变更都要先过这三条。
    """
    def theme_of(word: str) -> str:
        for scene in vocab["scenes"]:
            for theme in scene["themes"]:
                for item in theme["items"]:
                    if item["en"] == word:
                        return theme["key"]
        return ""

    assert theme_of("landlord/landlady") == "people"
    assert theme_of("deposit") == "fees"
    assert theme_of("theme park") == "tourist-attraction"
    assert theme_of("living room") == "room-area"


def test_theme_keys_are_unique_within_scene(vocab):
    for scene in vocab["scenes"]:
        keys = [t["key"] for t in scene["themes"]]
        assert len(keys) == len(set(keys)), (scene["key"], keys)
