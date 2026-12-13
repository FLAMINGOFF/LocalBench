"""Original parallel language exercises, with controlled distractors."""

from .task_reasoning import choices, pair

# Bilingual factual associations. A relation is scoped to one group, never inferred
# from the other choices. Distractors are always sampled within the same domain.
_FACTS = [
    (
        "作品/作者",
        "work/author",
        [
            ("红楼梦", "Dream of the Red Chamber", "曹雪芹", "Cao Xueqin"),
            ("西游记", "Journey to the West", "吴承恩", "Wu Cheng'en"),
            ("呐喊", "Call to Arms", "鲁迅", "Lu Xun"),
            ("骆驼祥子", "Rickshaw Boy", "老舍", "Lao She"),
            ("围城", "Fortress Besieged", "钱锺书", "Qian Zhongshu"),
            ("边城", "Border Town", "沈从文", "Shen Congwen"),
            ("家", "Family", "巴金", "Ba Jin"),
            ("雷雨", "Thunderstorm", "曹禺", "Cao Yu"),
        ],
    ),
    (
        "诗篇/作者",
        "poem/poet",
        [
            ("春望", "Spring View", "杜甫", "Du Fu"),
            ("静夜思", "Quiet Night Thought", "李白", "Li Bai"),
            ("鹿柴", "Deer Enclosure", "王维", "Wang Wei"),
            ("春晓", "Spring Dawn", "孟浩然", "Meng Haoran"),
            ("钱塘湖春行", "Spring Outing at Qiantang Lake", "白居易", "Bai Juyi"),
            ("江雪", "River Snow", "柳宗元", "Liu Zongyuan"),
            ("登鹳雀楼", "Ascending Stork Tower", "王之涣", "Wang Zhihuan"),
            ("枫桥夜泊", "Night Mooring by Maple Bridge", "张继", "Zhang Ji"),
        ],
    ),
    (
        "名胜/所在城市",
        "landmark/city",
        [
            ("拙政园", "Humble Administrator's Garden", "苏州", "Suzhou"),
            ("颐和园", "Summer Palace", "北京", "Beijing"),
            ("岳麓书院", "Yuelu Academy", "长沙", "Changsha"),
            ("黄鹤楼", "Yellow Crane Tower", "武汉", "Wuhan"),
            ("秦始皇兵马俑", "Terracotta Army", "西安", "Xi'an"),
            ("夫子庙秦淮风光带", "Qinhuai Confucius Temple area", "南京", "Nanjing"),
            ("武侯祠博物馆（锦里旁）", "Wuhou Shrine by Jinli", "成都", "Chengdu"),
            ("滕王阁", "Pavilion of Prince Teng", "南昌", "Nanchang"),
        ],
    ),
    (
        "传统节日/农历日期",
        "festival/lunar date",
        [
            ("春节", "Spring Festival", "正月初一", "month 1 day 1"),
            ("元宵节", "Lantern Festival", "正月十五", "month 1 day 15"),
            ("龙抬头", "Dragon Heads-raising Day", "二月初二", "month 2 day 2"),
            ("端午节", "Dragon Boat Festival", "五月初五", "month 5 day 5"),
            ("七夕", "Qixi", "七月初七", "month 7 day 7"),
            ("中秋节", "Mid-Autumn Festival", "八月十五", "month 8 day 15"),
            ("重阳节", "Double Ninth", "九月初九", "month 9 day 9"),
            ("腊八节", "Laba Festival", "腊月初八", "month 12 day 8"),
        ],
    ),
    (
        "成语/含义",
        "idiom/meaning",
        [
            ("画蛇添足", "adding feet to a snake", "多此一举", "spoil by overdoing"),
            ("守株待兔", "waiting at a tree stump for rabbits", "寄望偶然好运", "depend on luck"),
            ("刻舟求剑", "marking a boat to find a sword", "拘泥不知变通", "ignore changing conditions"),
            ("亡羊补牢", "repairing a pen after losing sheep", "出错后及时补救", "remedy a loss promptly"),
            ("井底之蛙", "frog at the bottom of a well", "见识狭隘", "have a narrow outlook"),
            ("拔苗助长", "pulling seedlings upward", "急于求成反坏事", "harm by forcing growth"),
            ("掩耳盗铃", "covering ears while stealing a bell", "自欺欺人", "deceive oneself"),
            ("杯弓蛇影", "mistaking a bow reflection for a snake", "无端疑惧", "be needlessly suspicious"),
        ],
    ),
    (
        "古籍/相关人物",
        "classic/associated figure",
        [
            ("史记", "Records of the Grand Historian", "司马迁", "Sima Qian"),
            ("资治通鉴", "Comprehensive Mirror for Aid in Government", "司马光", "Sima Guang"),
            ("本草纲目", "Compendium of Materia Medica", "李时珍", "Li Shizhen"),
            ("天工开物", "Exploitation of the Works of Nature", "宋应星", "Song Yingxing"),
            ("梦溪笔谈", "Dream Pool Essays", "沈括", "Shen Kuo"),
            ("齐民要术", "Essential Techniques for the Welfare of the People", "贾思勰", "Jia Sixie"),
            ("水经注", "Commentary on the Water Classic", "郦道元", "Li Daoyuan"),
            ("茶经", "Classic of Tea", "陆羽", "Lu Yu"),
        ],
    ),
    (
        "中国省份/省会",
        "Chinese province/capital",
        [
            ("福建", "Fujian", "福州", "Fuzhou"),
            ("云南", "Yunnan", "昆明", "Kunming"),
            ("江西", "Jiangxi", "南昌", "Nanchang"),
            ("河南", "Henan", "郑州", "Zhengzhou"),
            ("浙江", "Zhejiang", "杭州", "Hangzhou"),
            ("安徽", "Anhui", "合肥", "Hefei"),
            ("湖北", "Hubei", "武汉", "Wuhan"),
            ("辽宁", "Liaoning", "沈阳", "Shenyang"),
        ],
    ),
    (
        "地支/生肖",
        "earthly branch/zodiac animal",
        [
            ("子", "Zi", "鼠", "Rat"),
            ("丑", "Chou", "牛", "Ox"),
            ("寅", "Yin", "虎", "Tiger"),
            ("卯", "Mao", "兔", "Rabbit"),
            ("辰", "Chen", "龙", "Dragon"),
            ("巳", "Si", "蛇", "Snake"),
            ("午", "Wu", "马", "Horse"),
            ("未", "Wei", "羊", "Goat"),
            ("申", "Shen", "猴", "Monkey"),
            ("酉", "You", "鸡", "Rooster"),
            ("戌", "Xu", "狗", "Dog"),
            ("亥", "Hai", "猪", "Pig"),
        ],
    ),
    (
        "物理量/国际单位",
        "physical quantity/SI unit",
        [
            ("电流", "electric current", "安培", "ampere"),
            ("力", "force", "牛顿", "newton"),
            ("功率", "power", "瓦特", "watt"),
            ("频率", "frequency", "赫兹", "hertz"),
            ("物质的量", "amount of substance", "摩尔", "mole"),
            ("电阻", "resistance", "欧姆", "ohm"),
            ("压强", "pressure", "帕斯卡", "pascal"),
            ("磁通量", "magnetic flux", "韦伯", "weber"),
        ],
    ),
    (
        "化学元素/符号",
        "element/symbol",
        [
            (cn, en, s, s)
            for cn, en, s in [
                ("钠", "sodium", "Na"),
                ("钾", "potassium", "K"),
                ("铁", "iron", "Fe"),
                ("金", "gold", "Au"),
                ("银", "silver", "Ag"),
                ("铜", "copper", "Cu"),
                ("汞", "mercury", "Hg"),
                ("铅", "lead", "Pb"),
            ]
        ],
    ),
    (
        "行星/从太阳起的序号",
        "planet/order from Sun",
        [
            (cn, en, str(i), str(i))
            for i, (cn, en) in enumerate(
                [
                    ("水星", "Mercury"),
                    ("金星", "Venus"),
                    ("地球", "Earth"),
                    ("火星", "Mars"),
                    ("木星", "Jupiter"),
                    ("土星", "Saturn"),
                    ("天王星", "Uranus"),
                    ("海王星", "Neptune"),
                ],
                1,
            )
        ],
    ),
    (
        "音乐作品/作曲家",
        "musical work/composer",
        [
            ("黄河大合唱", "Yellow River Cantata", "冼星海", "Xian Xinghai"),
            ("义勇军进行曲", "March of the Volunteers", "聂耳", "Nie Er"),
            ("四季（小提琴协奏曲）", "The Four Seasons (violin concertos)", "维瓦尔第", "Vivaldi"),
            ("天鹅湖", "Swan Lake", "柴可夫斯基", "Tchaikovsky"),
            ("魔笛", "The Magic Flute", "莫扎特", "Mozart"),
            ("英雄交响曲", "Eroica Symphony", "贝多芬", "Beethoven"),
            ("蓝色多瑙河", "The Blue Danube", "小约翰·施特劳斯", "Johann Strauss II"),
            ("卡门", "Carmen", "比才", "Bizet"),
        ],
    ),
]


def culture(r):
    # Cross-associations require two facts. Reversals and distractor checks change the operation.
    for style in range(6):
        for offset in range(12):
            for group, (zh, en, items) in enumerate(_FACTS):
                if offset >= len(items):
                    continue
                a = items[offset]
                b, c, d, e = r.sample([x for x in items if x != a], 4)

                def link(x, y):
                    return x[0] + " / " + y[2], x[1] + " / " + y[3]

                if style == 0:
                    q = choices(
                        r,
                        f"按“{zh}”配对，{a[0]} 对应哪项？",
                        f"Match {en}. Which corresponds to {a[1]}?",
                        [x[2:] for x in (a, b, c, d)],
                    )
                elif style == 1:
                    q = choices(
                        r,
                        f"在“{zh}”中，哪项与 {a[2]} 对应？",
                        f"For {en}, which belongs with {a[3]}?",
                        [x[:2] for x in (a, b, c, d)],
                    )
                elif style == 2:
                    q = choices(
                        r,
                        f"哪组{zh}配对正确？",
                        f"Which {en} pairing is correct?",
                        [link(a, a), link(b, d), link(c, e), link(d, c)],
                    )
                elif style == 3:
                    q = choices(
                        r,
                        f"找出错误的{zh}配对。",
                        f"Find the mismatched {en} pair.",
                        [link(a, e), link(b, b), link(c, c), link(d, d)],
                    )
                elif style == 4:
                    opts = [
                        (x[2] + "、" + y[2], x[3] + " and " + y[3])
                        for x, y in ((a, b), (b, a), (a, c), (d, b))
                    ]
                    q = choices(
                        r,
                        f"按{zh}，{a[0]} 和 {b[0]} 依次对应什么？",
                        f"By {en}, match {a[1]} then {b[1]} in order.",
                        opts,
                    )
                else:
                    opts = [
                        (x[0] + "、" + y[0], x[1] + " and " + y[1])
                        for x, y in ((a, b), (b, a), (a, c), (d, b))
                    ]
                    q = choices(
                        r,
                        f"按{zh}的逆向关系，{a[2]} 和 {b[2]} 依次对应什么？",
                        f"Reverse the {en} mapping. Match {a[3]} then {b[3]} in order.",
                        opts,
                    )
                for row in q:
                    row.update(
                        family=f"association-{group + 1}-{style + 1}",
                        difficulty=("easy", "medium", "hard")[style // 2],
                    )
                yield q


def reading(r):
    a, b, c = r.sample(
        "Ada Bo Cai Dana Eli Fern Gus Hao Ivy Jia Ken Lumi Mona Nora Ota Pia Quinn Rui".split(), 3
    )
    x, y, z = r.sample(range(15, 90), 3)
    book = r.choice("Echo Shore River Lotus Kite Home Valley Star".split())
    return [
        pair(
            f"{a} 原订了《{book}》。{b} 后来为 {c} 代领同名书，馆员特意说明 {a} 的那本仍在柜台。谁还没领到原订的书？只写名字。",
            f"{a} reserved {book}. Later {b} collected a copy of the title for {c}. The clerk noted that the reserved copy remained at the desk. Who had yet to collect the reservation? Name only.",
            a,
            "exact",
        ),
        pair(
            f"旧通告把会场标为 {x}。改期后，{a} 收到新邮件，主题写着“改至 {y}”，正文又勘误为 {z}。以正文为准，去几号会场？",
            f"The original notice named room {x}. After rescheduling, {a} got a message titled 'Moved to {y}'. The body corrected the title to {z}. Which room applies if the body controls?",
            z,
        ),
        pair(
            f"前台有 {x} 份资料。{a} 送来 {y} 份样张，未计入库存。{b} 退回 {z} 份可用的旧版，管理员说旧版也可发放。现在能发多少份？",
            f"The desk had {x} copies. {a} brought {y} samples excluded from stock. {b} returned {z} usable old copies that the manager accepted for distribution. How many can be issued now?",
            x + z,
        ),
        pair(
            f"公园北门施工，南门只供员工。早班志愿者 {a} 不是员工，获准从东门进入。{b} 是员工，须走南门。两人中谁应走东门？只写名字。",
            f"North gate is closed. South gate is staff only. Morning volunteer {a} is not staff and has east gate permission. Employee {b} must use south. Who should take east? Name only.",
            a,
            "exact",
        ),
        pair(
            f"{a} 把表格交给 {b} 校对。后者让 {c} 复印，但要求收回原件。复印结束后，谁应把原件交还给 {b}？只写名字。",
            f"{a} handed a form to {b} for checking. The latter asked {c} to copy it and return the original. Who owes {b} the original after copying? Name only.",
            c,
            "exact",
        ),
        pair(
            f"本月 {x} 位新会员，每人付 {y} 元押金。管理员 {a} 另外收到 {z} 元会费。押金全部退还后，本月这两项净收入是多少元？",
            f"The {x} new members each paid a {y}-credit deposit. Treasurer {a} also collected {z} credits in dues. After full deposit refunds, what net revenue remains?",
            z,
        ),
        pair(
            f"原计划拍摄 {x} 分钟、剪辑 {y} 分钟。{a} 提前 {z} 分钟到场等候，但拍摄与剪辑分别按原时长依次进行。只算工作时间多少分钟？",
            f"Filming was scheduled for {x} minutes and editing for {y}. {a} arrived {z} minutes early and waited. The two jobs then ran sequentially as planned. How many minutes were spent working?",
            x + y,
        ),
        pair(
            f"候选人 {a}、{b}、{c} 的公开票分别为 {x}、{y}、{z}。复核时只把 {a} 的全部票转给 {c}。谁最终得票最多？只写名字，并列则写 TIE。",
            f"Candidates {a}, {b}, {c} received {x}, {y}, {z} votes. On review all of {a}'s votes moved to {c}. Who won after the change? Answer TIE if tied, else name only."
            if x + z != y
            else f"Of {x}, {y}, {z} votes for {a}, {b}, {c}, transfer all from {a} to {c}. Do the two remaining candidates tie? Only TIE or NO.",
            c if x + z > y else b if x + z < y else "TIE",
            "exact",
        ),
        pair(
            f"实验开箱 {x} 件。检测员 {a} 标记每第 3 件为抽样品，其余封存。后来送来的 {z} 件未开箱。开箱后封存了几件？",
            f"The lab opened {x} units. Inspector {a} sampled every third unit and sealed the rest. The next {z} units stayed unopened. How many opened units were sealed?",
            x - x // 3,
        ),
        pair(
            f"售票员 {a} 说票价 {x} 元，{b} 听成了 {y} 元。确认后 {b} 买了两张，又使用了 {min(z, x)} 元抵用券。应支付多少元？",
            f"Agent {a} quoted {x} per ticket. {b} misheard {y}. After confirming the price, {b} bought two tickets with a {min(z, x)} credit voucher. Total due?",
            2 * x - min(z, x),
        ),
        pair(
            f"预约表上有 {x} 个家庭，每户两人。{a} 通知新增 {y} 名个人访客。当天新增访客中每第 5 人取消，原预约全到。到场多少人？",
            f"Bookings cover {x} two-person households. {a} added {y} solo visitors. Every fifth addition canceled. The original bookings all attended. Give attendance.",
            2 * x + y - y // 5,
        ),
        pair(
            f"{a} 阅读报告时把草案的 {x} 万元和修订稿的 {y} 万元相加。{b} 指出修订稿替代草案，另列 {z} 万元税金未计入。含税金额比误算金额多多少万元？可为负。",
            f"{a} added a draft budget of {x} to its revision of {y}. {b} says the revision replaces the draft and excludes {z} tax. Give the corrected total minus {a}'s mistaken total. Negative is allowed.",
            z - x,
        ),
    ]


def english(r):
    # Grammatical agreement, temporal reference, usage, entailment and textual reasoning.
    names = r.sample(
        "Audrey Bella Caleb Dora Emma Felix Grace Henry Iris Julian Kira Louis Maria Nico Olive Paul".split(),
        3,
    )
    a, b, c = names
    place = r.choice(
        "station studio gallery library school cafe observatory harbor clinic park theater workshop".split()
    )
    noun = r.choice(
        "folder chair parcel notebook ticket letter basket picture suitcase lamp uniform poster".split()
    )
    p, q = r.sample(range(13, 89), 2)
    prompts = [
        (f"Neither {a} nor {b} ___ left the {place} yet.", "has", "have", "having", "are"),
        (f"The {noun}, together with {a}'s books, ___ on the shelf.", "is", "are", "be", "being"),
        (f"By the time {b} reached the {place} yesterday, {a} ___ already left.", "had", "has", "will", "is"),
        (
            f"Had {a} known the {place} was closed yesterday, they ___ gone there.",
            "would not have",
            "will not have",
            "do not",
            "are not",
        ),
        (
            f"{a} asked whether {b} ___ the {noun} the day before.",
            "had taken",
            "will take",
            "takes",
            "taking",
        ),
        (
            f"The {noun} belongs to {a}. Complete the sentence: That is ___ {noun}.",
            f"{a}'s",
            f"{a}s'",
            f"{a}s",
            f"{a}'",
        ),
        (
            f"{a} has worked at the {place} ___ {2000 + p % 20}, and still does.",
            "since",
            "for",
            "during",
            "until",
        ),
        (f"Hardly ___ {a} arrived at the {place} when the lights went out.", "had", "has", "was", "did"),
        (
            f"The committee at the {place} insisted that {a} ___ informed immediately. Use the subjunctive.",
            "be",
            "is",
            "was",
            "being",
        ),
        (
            f"{a} delivered a {noun} to {b}, who passed it to {c}. In that sentence, who does 'who' refer to?",
            b,
            a,
            c,
            "the item",
        ),
        (
            f"{a} missed the {place} opening because the train was late. What caused the absence?",
            "a delayed train",
            "an early train",
            "a late opening",
            "a canceled opening",
        ),
        (
            f"{a} will go to the {place} only if {b} goes. {b} stays home. What follows?",
            f"{a} does not go",
            f"{a} goes",
            "both go",
            "nothing follows",
        ),
        (
            f"{a} said 'I might visit the {place}.' Which statement preserves the certainty level?",
            "A visit is possible.",
            "A visit is certain.",
            "A visit is impossible.",
            "A visit already happened.",
        ),
        (
            f"Every one of the {p} boxes at the {place} contains a {noun}. What must be true?",
            "No box lacks that item.",
            "Exactly one box contains it.",
            "All boxes are empty.",
            "All boxes contain only that item.",
        ),
        (
            f"After {b} found the {noun}, {a} called {c}. Which happened first?",
            f"{b} found the item",
            f"{a} called {c}",
            "both were simultaneous",
            "timing is unknown",
        ),
        (
            f"{a} used to work at the {place}. Which paraphrase best captures the usual implication?",
            "It was a past job.",
            "It is a future plan.",
            "The job starts today.",
            "It was never a job.",
        ),
        (
            f"{a} disagrees with {b}, yet recommends the {noun}. What relation does 'yet' signal?",
            "contrast",
            "cause",
            "purpose",
            "sequence",
        ),
        (
            f"The {place} waived its {p}-credit fee for {a}. What did 'waived' mean?",
            "did not require payment",
            "doubled payment",
            "paid in advance",
            "delayed a meeting",
        ),
        (
            f"{a} completed {p} tasks in the morning, {q} in the afternoon. How many altogether?",
            str(p + q),
            str(p * q),
            str(p),
            str(q),
        ),
        (
            f"A {noun} cost {p} dollars. {a} paid {p + q} dollars. How much change was due?",
            str(q),
            str(p),
            str(p + q),
            str(p + q + 1),
        ),
        (
            f"The {place} admits groups of at most {p}. How many groups are needed for {p * q + 1} guests?",
            str(q + 1),
            str(q),
            str(q + 2),
            str(q - 1),
        ),
        (
            f"{a} has {p} more tokens than {b}. Together they have {p + 2 * q}. How many does {b} have?",
            str(q),
            str(p + q),
            str(p),
            str(2 * q + p),
        ),
        (
            f"{a} files records in ascending numerical order. Which of {p}, {q}, {p + q} goes last?",
            str(p + q),
            str(p),
            str(q),
            "none",
        ),
        (
            f"Of {p} scheduled tours at the {place}, all but {q % p} ran. How many were cancelled?",
            str(q % p),
            str(p),
            str(p + q),
            str(p + q + 1),
        ),
    ]
    for i, (prompt, *options) in enumerate(prompts):
        chosen = choices(r, prompt, prompt, [(v, v) for v in options])[1]
        chosen.update(language="en", difficulty=("medium", "easy", "hard")[i % 3], family=f"english-{i + 1}")
        yield chosen
