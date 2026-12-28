"""Conservative multilingual classification. Never use the user's query as evidence."""

import re
from unicodedata import normalize

from acg_hunter.normalization.characters import EXTRA

RULES = {
    "动画漫画": r"动漫|動漫|动画(?!效果|特效教程|设置)|動畫|漫画|漫畫|番剧|番劇|新番|追番|国创|国漫|二次元|手书|手書き|アニメ|マンガ|まんが|\b(?:anime|manga|manhwa|donghua|animation|animated short|comic con|webtoon|animación|animé|acgn?|amv|mad)\b",
    "游戏": r"游戏|遊戲|遊戯王|游戯王|王者荣耀|王者榮耀|绝区零|絕區零|鸣潮|鳴潮|星穹铁道|星穹鐵道|怪物猎人|怪物獵人|最终幻想|最終幻想|电玩|手遊|手游|独立游|游戏引擎|实况攻略|游戏实况|电竞|電競|ゲーム|\b(?:video ?games?|games?|gaming|gameplay|gamedev|esports|jrpg|rpg|godot|visual novels?|jeux? vidéo)\b",
    "轻小说": r"轻小说|輕小說|ライトノベル|ラノベ|\blight novels?\b",
    "同人及周边": r"同人|漫展|漫博|痛车|手办|手辦|谷子开箱|声优|聲優|声優|コスプレ|虚拟主播|虚拟up主|\b(?:cosplay(?:er)?|vtubers?|seiyuu|comiket|fanart|vocaloid)\b",
    "作品或系列": r"芙莉莲|芙莉蓮|フリーレン|鬼灭之刃|鬼滅の刃|鬼滅之刃|火影忍者|海贼王|海賊王|名侦探柯南|宝可梦|寶可夢|原神|崩坏|崩壞|明日方舟|塞尔达|塞爾達|黑神话悟空|我的世界(?!里)|英雄联盟|碧蓝航线|ポケモン|\b(?:genshin impact|frieren|minecraft|honkai|pokémon|pokemon|naruto|zelda|league of legends|arknights|hololive)\b",
}
OFF = r"财经|房产|炒股|股市|股票|楼市|带货|直播卖货|美食|探店|减肥|理财|厨艺|菜谱|相亲|汽车测评|新闻联播|时政|足球|篮球|健身|护肤|\b(?:politics|mortgage|stock market|cooking|recipes?|fitness|football|investing|real estate|nba|nfl|baseball|soccer|basketball|news & politics)\b"
MUSIC = r"纯音乐|音乐合集|音乐现场|歌曲串烧|主题曲完整版|演唱会完整版|翻唱|歌ってみた|\b(?:official music video|full album|original soundtrack|music mix|ost|lyrics video|lyrics|mv)\b"
AMBIG = r"游戏规则|爱情游戏|恋爱游戏人生|权力的游戏|鱿鱼游戏|健身游戏|心理游戏|亲子游戏|小游戏惩罚|game of thrones|squid game|mind games|olympic games|party games?|the hunger games|board games?"


def norm(s):
    return normalize("NFKC", s or "").casefold()


def classify(meta):
    title = norm(meta.get("title") + " " + meta.get("part_title", ""))
    cat = norm(meta.get("category"))
    tags = norm(" ".join(meta.get("tags") or []))
    if cat in ("music", "音乐", "音樂") or re.search(MUSIC, title):
        return dict(label="excluded", reasons=["独立音乐内容"])
    evidence = []
    strong = False
    for name, field in [("标题", title), ("分区", cat), ("标签", tags)]:
        for group, rule in RULES.items():
            hit = re.search(rule, re.sub(AMBIG, " ", field))
            if hit:
                evidence.append(f"{name}·{group}·{hit[0]}")
                if name == "标题" or (name == "分区" and field != "film & animation"):
                    strong = True
    for values in EXTRA.values():
        match = next((n for n in values if n and n in title), None)
        if match:
            evidence.append("角色译名·" + match)
    negative = re.search(OFF, title + " " + cat)
    if (
        cat in ("sports", "pets & animals", "travel & events", "autos & vehicles", "howto & style")
        and not strong
    ):
        return dict(label="excluded", reasons=["无 ACG 标题证据·" + cat])
    if negative:
        evidence.append("非 ACG 线索·" + negative[0])
        label = "review" if strong else "excluded"
    elif strong or (
        len(evidence) >= 2
        and (cat == "film & animation" or any(x.startswith("角色") for x in evidence))
    ):
        label = "acg"
    else:
        label = "review"
    return dict(label=label, reasons=evidence or ["标题、分区和标签缺少明确线索"])
