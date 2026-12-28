# -*- coding: utf-8 -*-
"""
domain_lexicon.py — semantic-domain lexicon + cross-domain vector distance
(a hybrid MIPVU x Wmatrix implementation).

Design notes (for maintainers):
- This module is a simplified offline stand-in for Wmatrix (USAS): a bilingual "cue
  lexicon" covering the 21 USAS major classes. Words are classed by their most frequent
  BASIC sense; ambiguous words get their contextual domain from the LLM at annotation
  time — the lexicon tag is only a pre-screening signal.
- The semantic-domain vector space = a vector representation of the 21 USAS major
  classes; cross-class distance is adjusted by a "domain affinity matrix" whose values
  are set from cross-domain mapping pairs that occur frequently in the conceptual-
  metaphor literature (Lakoff & Johnson 1980; Steen et al. 2010; Charteris-Black 2004).
- Distance semantics: distance = 1 - cos(basic_domain_vector, context_domain_vector),
  then adjusted by hierarchical rules: same major class -> 0.25 (within-class drift);
  different classes -> 1 - affinity. Range 0-1; higher = basic and contextual meanings
  further apart = stronger metaphorical evidence.
  Thresholds: > 0.75 strong cross-domain (strong metaphorical evidence);
  0.45-0.75 borderline; < 0.45 basically same domain (leans literal).
"""
import json
import os

# ---------------------------------------------------------------------------
# 1. The 21 USAS major classes
# ---------------------------------------------------------------------------
DOMAINS = {
    "A": {"name_en": "General and abstract terms", "name_zh": "一般与抽象概念"},
    "B": {"name_en": "Anatomy and biology",        "name_zh": "身体与生物学"},
    "C": {"name_en": "Arts and crafts",            "name_zh": "艺术与工艺"},
    "E": {"name_en": "Emotional states",           "name_zh": "情感状态"},
    "F": {"name_en": "Food, drink and farming",    "name_zh": "食物与农业"},
    "G": {"name_en": "Government and public sector", "name_zh": "政府与公共领域"},
    "H": {"name_en": "Natural objects",            "name_zh": "自然物"},
    "I": {"name_en": "Money and commerce",         "name_zh": "货币与商业"},
    "K": {"name_en": "Entertainment, sports and games", "name_zh": "娱乐体育游戏"},
    "L": {"name_en": "Life and living things",     "name_zh": "生命与生物"},
    "M": {"name_en": "Movement, location, travel and transport", "name_zh": "运动位置旅行"},
    "N": {"name_en": "Numbers and measurement",    "name_zh": "数量与测量"},
    "O": {"name_en": "Names and surnames",         "name_zh": "人名"},
    "P": {"name_en": "Education",                  "name_zh": "教育"},
    "Q": {"name_en": "Psychologically related states", "name_zh": "心理状态"},
    "S": {"name_en": "Social actions, states and processes", "name_zh": "社会行为与关系"},
    "T": {"name_en": "Time",                       "name_zh": "时间"},
    "U": {"name_en": "Buildings, housing and materials", "name_zh": "建筑与材料"},
    "V": {"name_en": "Water, liquids, gases and sound", "name_zh": "水液体气体声音"},
    "W": {"name_en": "Weather and climate",        "name_zh": "天气气候"},
    "X": {"name_en": "Psychological actions and perception", "name_zh": "心理行为与感知"},
    "Y": {"name_en": "Science and technology",     "name_zh": "科学技术"},
    "Z": {"name_en": "Geographical names",         "name_zh": "地理名称"},
}

# ---------------------------------------------------------------------------
# 2. Bilingual cue lexicon (classed by basic sense; a pre-screening signal only,
#    never the final judgment)
# ---------------------------------------------------------------------------
LEXICON = {
    "A": {
        "en": ["thing", "way", "point", "fact", "case", "level", "part", "form", "type", "kind",
               "issue", "aspect", "side", "end", "result", "basis", "view", "idea", "question",
               "problem", "example", "matter", "area", "cause", "reason", "nature", "condition",
               "situation", "instance", "sense", "meaning", "manner", "model", "pattern", "element",
               "feature", "principle", "system", "structure", "quality", "character", "state",
               "process", "extent", "degree", "scope", "criterion", "aim", "purpose", "goal"],
        "zh": ["东西", "方面", "问题", "情况", "事情", "方式", "方法", "观点", "想法", "例子",
               "原因", "结果", "基础", "水平", "部分", "形式", "类型", "性质", "意义", "内容",
               "领域", "程度", "范围", "标准", "角度", "条件", "状况", "道理", "原则", "体系",
               "要素", "特征", "目标", "目的", "逻辑", "概念", "本质", "方面面", "框架", "模式"],
    },
    "B": {
        "en": ["body", "head", "eye", "hand", "heart", "mouth", "face", "arm", "leg", "brain",
               "blood", "bone", "skin", "back", "shoulder", "stomach", "ear", "nose", "finger",
               "muscle", "nerve", "organ", "cell", "tooth", "throat", "chest", "waist", "lip",
               "tongue", "spine", "joint", "flesh", "hair", "tear", "sweat", "pulse", "gut",
               "lung", "liver", "eye", "pupil", "palm", "claw", "spine", "heart", "limb"],
        "zh": ["身体", "头", "眼睛", "手", "心脏", "口", "脸", "胳膊", "腿", "大脑", "血液",
               "骨头", "皮肤", "背", "肩膀", "胃", "耳朵", "鼻子", "手指", "肌肉", "神经",
               "器官", "细胞", "牙齿", "喉咙", "胸口", "腰", "嘴唇", "舌头", "脊椎", "关节",
               "血肉", "头发", "泪水", "汗水", "脉搏", "肺", "肝脏", "手掌", "眉", "目", "足", "臂"],
    },
    "C": {
        "en": ["art", "music", "song", "dance", "painting", "picture", "drawing", "film", "novel",
               "poem", "story", "play", "design", "style", "color", "sculpture", "theatre",
               "performance", "artist", "drama", "melody", "rhythm", "brush", "canvas", "craft",
               "portrait", "painting", "chapter", "literature", "fiction", "poetry", "actor",
               "scene", "stage", "chorus", "image"],
        "zh": ["艺术", "音乐", "歌曲", "舞蹈", "绘画", "图画", "电影", "小说", "诗歌", "故事",
               "戏剧", "设计", "风格", "色彩", "雕塑", "表演", "旋律", "节奏", "画", "曲",
               "剧", "书法", "作品", "文学", "虚构", "演员", "场景", "舞台", "合唱", "形象"],
    },
    "E": {
        "en": ["love", "hate", "fear", "anger", "joy", "sadness", "hope", "pride", "shame",
               "guilt", "envy", "jealousy", "anxiety", "happiness", "sorrow", "delight",
               "passion", "emotion", "feeling", "affection", "disgust", "excitement", "panic",
               "comfort", "relief", "despair", "courage", "sympathy", "desire", "grief",
               "hatred", "delight", "cheer", "dread", "misery", "bliss", "terror", "warmth"],
        "zh": ["爱", "恨", "恐惧", "愤怒", "喜悦", "悲伤", "希望", "骄傲", "羞耻", "内疚",
               "嫉妒", "焦虑", "幸福", "痛苦", "激情", "情感", "感情", "厌恶", "兴奋", "恐慌",
               "安慰", "绝望", "勇气", "同情", "担心", "高兴", "生气", "害怕", "欲望", "悲痛",
               "憎恨", "欢乐", "畏惧", "苦难", "幸福感", "恐怖", "温情", "感动"],
    },
    "F": {
        "en": ["food", "bread", "meat", "fruit", "apple", "rice", "fish", "egg", "milk", "salt",
               "sugar", "tea", "coffee", "wine", "meal", "soup", "dish", "cake", "vegetable",
               "grain", "wheat", "harvest", "farm", "crop", "seed", "taste", "flavor", "cook",
               "eat", "drink", "bite", "chew", "swallow", "digest", "hunger", "appetite",
               "honey", "fruitful", "ripe", "raw", "crumb", "breadwinner"],
        "zh": ["食物", "面包", "肉", "水果", "苹果", "米饭", "鱼", "鸡蛋", "牛奶", "盐", "糖",
               "茶", "咖啡", "酒", "饭", "汤", "菜", "蛋糕", "蔬菜", "谷物", "小麦", "收获",
               "农场", "庄稼", "种子", "味道", "风味", "烹饪", "吃", "喝", "咬", "嚼", "吞",
               "消化", "饥饿", "胃口", "食欲", "粮食", "蜂蜜", "成熟", "生", "耕作", "品尝"],
    },
    "G": {
        "en": ["government", "state", "law", "court", "judge", "police", "prison", "army",
               "war", "battle", "enemy", "attack", "defend", "defense", "weapon", "soldier",
               "officer", "parliament", "policy", "election", "authority", "rule", "king",
               "president", "minister", "tax", "vote", "politics", "diplomacy", "conflict",
               "warfare", "combat", "strike", "campaign", "victory", "defeat", "treaty",
               "border", "military", "force", "power"],
        "zh": ["政府", "国家", "法律", "法庭", "法官", "警察", "监狱", "军队", "战争", "战役",
               "战斗", "敌人", "攻击", "保卫", "防御", "武器", "士兵", "军官", "议会", "政策",
               "选举", "权威", "统治", "国王", "总统", "部长", "税收", "投票", "政治", "外交",
               "冲突", "交战", "打击", "战役", "胜利", "失败", "条约", "军事", "武力", "权力"],
    },
    "H": {
        "en": ["mountain", "hill", "river", "lake", "sea", "ocean", "rock", "stone", "sand",
               "tree", "forest", "wood", "grass", "flower", "leaf", "root", "branch", "field",
               "land", "soil", "fire", "flame", "spark", "light", "wave", "valley", "cliff",
               "cave", "volcano", "earth", "sky", "star", "moon", "dust", "ash", "stream",
               "bush", "meadow", "landscape", "horizon", "island", "desert", "mine", "ore"],
        "zh": ["山", "丘陵", "河流", "湖", "海", "海洋", "岩石", "石头", "沙", "树", "森林",
               "木头", "草", "花", "叶子", "根", "树枝", "田野", "土地", "土壤", "火", "火焰",
               "火花", "光", "波浪", "山谷", "悬崖", "洞穴", "火山", "大地", "天空", "星星",
               "月亮", "尘埃", "灰烬", "江河", "溪流", "灌木", "草原", "风景", "地平线", "岛屿",
               "沙漠", "矿藏", "矿", "根基"],
    },
    "I": {
        "en": ["money", "price", "cost", "pay", "buy", "sell", "market", "trade", "business",
               "profit", "loss", "debt", "income", "salary", "wage", "wealth", "poverty",
               "rich", "poor", "cheap", "expensive", "value", "worth", "investment", "capital",
               "bank", "account", "budget", "economy", "fund", "currency", "coin", "cash",
               "spend", "save", "earn", "loan", "revenue", "fortune", "poverty"],
        "zh": ["钱", "价格", "成本", "支付", "买", "卖", "市场", "贸易", "生意", "利润", "亏损",
               "债务", "收入", "工资", "薪水", "财富", "贫穷", "富有", "便宜", "昂贵", "价值",
               "投资", "资本", "银行", "账户", "预算", "经济", "基金", "货币", "现金", "花费",
               "节省", "赚", "贷款", "金融", "收益", "财富", "浪费", "消费", "破产"],
    },
    "K": {
        "en": ["game", "sport", "match", "race", "win", "lose", "defeat", "victory", "champion",
               "team", "player", "opponent", "rival", "competition", "contest", "score", "goal",
               "ball", "card", "chess", "gamble", "bet", "luck", "prize", "tournament", "athlete",
               "coach", "referee", "audience", "spectator", "fun", "hobby", "play", "stake",
               "odds", "counter", "chance", "betting"],
        "zh": ["游戏", "体育", "比赛", "赛跑", "赢", "输", "失败", "胜利", "冠军", "团队",
               "运动员", "对手", "竞争", "竞赛", "比分", "目标", "球", "牌", "棋", "赌博",
               "运气", "奖品", "裁判", "观众", "乐趣", "爱好", "竞技", "球场", "赛场", "开局",
               "终局", "下注", "赌注", "胜算", "筹码"],
    },
    "L": {
        "en": ["plant", "animal", "creature", "dog", "cat", "bird", "horse", "wolf", "lion",
               "tiger", "sheep", "cow", "chicken", "insect", "snake", "worm", "life", "birth",
               "death", "grow", "born", "die", "alive", "breed", "species", "predator", "prey",
               "nest", "habitat", "wing", "tail", "claw", "fang", "hunt", "survival", "evolution",
               "organism", "mammal", "fruit", "thorn", "wither", "bloom", "sprout", "bud"],
        "zh": ["植物", "动物", "生物", "狗", "猫", "鸟", "马", "狼", "狮", "虎", "羊", "牛",
               "鸡", "昆虫", "蛇", "虫", "生命", "出生", "死亡", "生长", "诞生", "活", "繁殖",
               "物种", "捕食者", "猎物", "巢", "栖息地", "翅膀", "尾巴", "爪", "獠牙", "狩猎",
               "生存", "进化", "生物体", "哺乳", "荆棘", "凋零", "绽放", "发芽", "蓓蕾", "枯萎"],
    },
    "M": {
        "en": ["move", "motion", "travel", "journey", "road", "path", "route", "direction",
               "car", "train", "ship", "boat", "plane", "vehicle", "drive", "fly", "run",
               "walk", "step", "jump", "climb", "fall", "rise", "arrive", "depart", "destination",
               "distance", "speed", "cross", "enter", "exit", "boundary", "border", "edge", "top",
               "bottom", "front", "turn", "follow", "lead", "bring", "carry", "transport", "port",
               "bridge", "tunnel", "journey", "path", "milestone", "lane", "gate"],
        "zh": ["运动", "移动", "旅行", "旅程", "道路", "路径", "路线", "方向", "汽车", "火车",
               "船", "飞机", "驾驶", "飞", "跑", "走", "步", "跳", "爬", "跌落", "上升", "到达",
               "出发", "目的地", "距离", "速度", "穿过", "进入", "离开", "边界", "边缘", "顶部",
               "底部", "前方", "转向", "跟随", "带领", "带来", "携带", "运输", "港口", "桥梁",
               "隧道", "里程碑", "车道", "大门", "门槛", "路口", "征途", "跋涉"],
    },
    "N": {
        "en": ["number", "quantity", "amount", "size", "weight", "height", "length", "width",
               "depth", "measure", "count", "half", "quarter", "double", "single", "whole",
               "percentage", "million", "thousand", "hundred", "few", "many", "much", "little",
               "large", "small", "huge", "tiny", "scale", "rate", "ratio", "average", "total",
               "sum", "minimum", "maximum", "zero", "unit", "degree", "meter", "ton", "share"],
        "zh": ["数", "数量", "总量", "大小", "重量", "高度", "长度", "宽度", "深度", "测量",
               "计数", "一半", "四分之一", "双", "单", "整体", "百分比", "百万", "千", "百",
               "少", "多", "大", "小", "巨大", "微小", "规模", "比率", "比例", "平均", "总数",
               "总和", "最小", "最大", "零", "单位", "度", "米", "吨", "份额"],
    },
    "O": {
        "en": ["mr", "mrs", "surname", "name", "nickname", "title"],
        "zh": ["姓", "名", "姓氏", "名字", "绰号", "称号"],
    },
    "P": {
        "en": ["school", "university", "college", "student", "teacher", "professor", "lesson",
               "course", "class", "study", "learn", "teach", "exam", "test", "degree", "diploma",
               "knowledge", "education", "training", "homework", "book", "classroom", "campus",
               "library", "essay", "thesis", "curriculum", "graduate", "tuition", "textbook",
               "reading", "writing", "lecture", "seminar"],
        "zh": ["学校", "大学", "学院", "学生", "老师", "教授", "课", "课程", "班级", "学习",
               "教学", "考试", "测验", "学位", "文凭", "知识", "教育", "培训", "作业", "书",
               "教室", "校园", "图书馆", "论文", "大纲", "毕业", "学费", "课本", "阅读", "写作",
               "讲座", "研讨"],
    },
    "Q": {
        "en": ["mind", "thought", "memory", "dream", "imagination", "belief", "conscious",
               "unconscious", "mental", "intelligence", "wisdom", "foolish", "crazy", "sane",
               "know", "think", "believe", "remember", "forget", "realize", "understand", "aware",
               "attention", "focus", "concentrate", "confusion", "doubt", "certainty", "surprise",
               "opinion", "talk", "say", "tell", "discuss", "reason", "thought", "insight",
               "hunch", "notion", "conception"],
        "zh": ["心智", "思想", "记忆", "梦", "想象", "信念", "意识", "潜意识", "心理", "智力",
               "智慧", "愚蠢", "疯狂", "理智", "知道", "思考", "相信", "记住", "忘记", "意识到",
               "理解", "明白", "注意", "专注", "集中", "困惑", "怀疑", "确定", "惊讶", "震惊",
               "认知", "心态", "见解", "直觉", "概念", "洞察", "言语", "说", "谈", "讨论"],
    },
    "S": {
        "en": ["society", "social", "family", "friend", "community", "group", "member", "people",
               "person", "man", "woman", "child", "human", "nation", "country", "culture",
               "tradition", "custom", "religion", "struggle", "cooperation", "help", "support",
               "oppose", "agree", "disagree", "relationship", "marriage", "divorce", "status",
               "leader", "follower", "guest", "host", "stranger", "neighbour", "meeting", "party",
               "organization", "institution", "communication", "solidarity", "burden", "duty"],
        "zh": ["社会", "社会性", "家庭", "朋友", "社区", "群体", "成员", "人", "男人", "女人",
               "孩子", "人类", "民族", "国家", "文化", "传统", "习俗", "宗教", "斗争", "合作",
               "帮助", "支持", "反对", "同意", "不同意", "关系", "婚姻", "离婚", "地位", "领导",
               "追随者", "客人", "主人", "陌生人", "邻居", "会议", "聚会", "组织", "机构", "交流",
               "人际", "团结", "负担", "责任", "使命"],
    },
    "T": {
        "en": ["time", "year", "month", "week", "day", "hour", "minute", "second", "moment",
               "morning", "afternoon", "evening", "night", "dawn", "dusk", "today", "tomorrow",
               "yesterday", "past", "present", "future", "history", "century", "decade", "era",
               "period", "age", "season", "spring", "summer", "autumn", "winter", "clock",
               "calendar", "date", "deadline", "early", "late", "soon", "now", "then", "ago",
               "ancient", "modern", "temporary", "permanent", "eternal", "instant", "beginning", "end"],
        "zh": ["时间", "年", "月", "周", "天", "日", "小时", "分钟", "秒", "时刻", "早晨",
               "下午", "晚上", "夜晚", "黎明", "黄昏", "今天", "明天", "昨天", "过去", "现在",
               "未来", "历史", "世纪", "十年", "时代", "时期", "年代", "季节", "春天", "夏天",
               "秋天", "冬天", "时钟", "日历", "日期", "期限", "早", "晚", "不久", "古代",
               "现代", "暂时", "永久", "永恒", "瞬间", "开端", "尽头"],
    },
    "U": {
        "en": ["building", "house", "home", "room", "door", "window", "wall", "roof", "floor",
               "ceiling", "foundation", "pillar", "column", "beam", "tower", "castle", "palace",
               "temple", "church", "factory", "office", "structure", "construction", "framework",
               "architecture", "concrete", "brick", "steel", "cement", "glass", "demolition",
               "collapse", "ruin", "base", "roof", "cornerstone", "scaffold", "deck", "doorway"],
        "zh": ["建筑", "房子", "家", "房间", "门", "窗", "墙", "屋顶", "地板", "天花板", "地基",
               "支柱", "柱子", "横梁", "桥梁", "塔", "城堡", "宫殿", "庙宇", "教堂", "工厂",
               "办公室", "结构", "施工", "框架", "建筑学", "混凝土", "砖", "钢", "水泥", "玻璃",
               "倒塌", "废墟", "根基", "基石", "脚手架", "楼", "楼层", "大厦", "工程", "搭建",
               "坍塌", "崩塌", "柱石", "房梁", "墙壁"],
    },
    "V": {
        "en": ["water", "liquid", "oil", "juice", "beer", "rain", "steam", "vapor", "gas", "air",
               "smoke", "ice", "frost", "drop", "drip", "pour", "spill", "flood", "flow", "fluid",
               "sound", "noise", "voice", "silence", "loud", "quiet", "echo", "bubble", "splash",
               "soak", "drown", "sink", "float", "drain", "leak", "current", "tide", "deluge",
               "torrent", "gush", "surge", "billow"],
        "zh": ["水", "液体", "油", "汁", "啤酒", "雨", "蒸汽", "气体", "空气", "烟", "冰",
               "霜", "滴", "浇", "洒", "溢", "洪水", "流", "流体", "声音", "噪音", "声音",
               "寂静", "响亮", "安静", "回声", "气泡", "溅", "浸泡", "淹没", "沉", "浮",
               "排水", "漏", "流动", "潮", "洪流", "涌", "波涛", "激流", "泛滥", "漩涡"],
    },
    "W": {
        "en": ["weather", "snow", "storm", "wind", "thunder", "lightning", "hurricane", "typhoon",
               "tornado", "cloud", "fog", "sunshine", "sun", "heat", "cold", "warm", "hot",
               "freeze", "frozen", "melt", "thaw", "hail", "drizzle", "downpour", "rainbow",
               "climate", "forecast", "temperature", "humidity", "drought", "sunny", "cloudy",
               "windy", "gale", "breeze", "chill", "frost"],
        "zh": ["天气", "雪", "暴风雨", "风暴", "风", "雷", "闪电", "飓风", "台风", "龙卷风",
               "云", "雾", "阳光", "太阳", "热", "冷", "温暖", "炎热", "结冰", "冰冻", "融化",
               "解冻", "冰雹", "细雨", "倾盆大雨", "彩虹", "气候", "预报", "温度", "湿度",
               "干旱", "晴朗", "多云", "大风", "微风", "寒冷", "霜"],
    },
    "X": {
        "en": ["see", "hear", "look", "watch", "listen", "feel", "sense", "perceive", "notice",
               "observe", "stare", "glance", "glimpse", "gaze", "weep", "cry", "laugh", "smile",
               "frown", "shout", "scream", "whisper", "yell", "tears", "sob", "giggle", "groan",
               "sigh", "witness", "gaze", "view", "vision", "blink", "glimpse"],
        "zh": ["看", "听", "望", "注视", "观察", "瞥", "凝视", "感觉", "感知", "注意", "流泪",
               "哭", "笑", "微笑", "皱眉", "喊", "尖叫", "低语", "叫喊", "交谈", "泪水", "呜咽",
               "咯咯笑", "呻吟", "叹息", "目睹", "聆听", "目光", "视线", "目睹", "看见", "听到"],
    },
    "Y": {
        "en": ["science", "technology", "machine", "engine", "motor", "computer", "internet",
               "software", "robot", "device", "tool", "instrument", "equipment", "gear", "lever",
               "wheel", "screw", "wire", "circuit", "battery", "energy", "electricity", "fuel",
               "mechanism", "system", "function", "operate", "calculate", "experiment",
               "laboratory", "chemical", "physics", "chemistry", "biology", "data", "code",
               "program", "network", "digital", "electronic", "laser", "telescope", "engine",
               "cogs", "algorithm", "output", "input"],
        "zh": ["科学", "技术", "机器", "发动机", "马达", "电脑", "互联网", "软件", "机器人",
               "设备", "工具", "仪器", "装备", "齿轮", "杠杆", "轮子", "螺丝", "电线", "电路",
               "电池", "能量", "电力", "燃料", "机制", "系统", "功能", "运转", "计算", "实验",
               "实验室", "化学", "物理", "生物", "数据", "代码", "程序", "网络", "数字", "电子",
               "激光", "望远镜", "齿轮组", "链条", "算法", "输出", "输入", "引擎"],
    },
    "Z": {
        "en": ["china", "america", "europe", "asia", "city", "town", "village", "capital",
               "province", "county", "region", "district", "continent", "world", "london",
               "beijing", "shanghai", "paris", "tokyo", "africa", "russia"],
        "zh": ["中国", "美国", "欧洲", "亚洲", "城市", "城镇", "村庄", "首都", "省", "县",
               "地区", "区域", "大陆", "世界", "伦敦", "北京", "上海", "纽约", "巴黎", "非洲"],
    },
}

# ---------------------------------------------------------------------------
# 3. Domain affinity matrix (symmetric) — set from cross-domain mapping pairs that
#    occur frequently in the conceptual-metaphor literature.
#    Affinity a in [0,1]; cross-class distance = 1 - a; unlisted pairs default to 0.15.
# ---------------------------------------------------------------------------
AFFINITY = {
    ("B", "L"): 0.65, ("B", "H"): 0.50, ("L", "H"): 0.65, ("B", "V"): 0.40,
    ("B", "X"): 0.50, ("H", "W"): 0.65, ("H", "V"): 0.60, ("V", "W"): 0.70,
    ("H", "Z"): 0.50, ("H", "F"): 0.45, ("L", "F"): 0.50, ("F", "V"): 0.35,
    ("X", "Q"): 0.75, ("Q", "E"): 0.60, ("X", "E"): 0.60, ("Q", "A"): 0.50,
    ("X", "A"): 0.50, ("A", "Q"): 0.50, ("E", "V"): 0.40, ("E", "W"): 0.45,
    ("M", "T"): 0.40, ("M", "U"): 0.45, ("U", "C"): 0.40, ("M", "K"): 0.40,
    ("G", "S"): 0.60, ("S", "Q"): 0.40, ("G", "I"): 0.45, ("I", "Y"): 0.30,
    ("I", "S"): 0.45, ("C", "K"): 0.45, ("C", "X"): 0.40, ("L", "K"): 0.30,
    ("U", "G"): 0.35, ("Y", "U"): 0.40, ("P", "Q"): 0.40, ("P", "A"): 0.40,
    ("Y", "A"): 0.35, ("T", "M"): 0.40, ("V", "U"): 0.30, ("W", "V"): 0.70,
    ("G", "K"): 0.45, ("K", "S"): 0.40, ("E", "X"): 0.60, ("Q", "S"): 0.40,
    ("N", "A"): 0.45, ("N", "Y"): 0.35, ("I", "N"): 0.40, ("T", "A"): 0.35,
}

DEFAULT_AFFINITY = 0.15
SAME_BIG_CLASS_DISTANCE = 0.25

# Thresholds (turn the continuous distance into symbolic signals)
THRESHOLD_STRONG = 0.75   # > 0.75 strong cross-domain
THRESHOUND_WEAK = 0.45    # < 0.45 basically same domain

# ---------------------------------------------------------------------------
# 4. Approximate generic reference distribution (the expected-frequency baseline for
#    Wmatrix-style keyness analysis). Hand-calibrated approximation; normalized in use.
# ---------------------------------------------------------------------------
DEFAULT_REF_FREQ = {
    "A": 0.155, "B": 0.050, "C": 0.020, "E": 0.030, "F": 0.015, "G": 0.050,
    "H": 0.025, "I": 0.050, "K": 0.020, "L": 0.060, "M": 0.080, "N": 0.050,
    "O": 0.005, "P": 0.040, "Q": 0.080, "S": 0.120, "T": 0.070, "U": 0.020,
    "V": 0.025, "W": 0.030, "X": 0.090, "Y": 0.020, "Z": 0.005,
}

# ---------------------------------------------------------------------------
# 4b. Domain-corpus mode: domain sense lexicon + corpus reference baseline
#     (auto-loaded at import; can be overridden explicitly)
# ---------------------------------------------------------------------------
REFERENCES_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "references"))
FINANCE_LEXICON_PATH = os.path.join(REFERENCES_DIR, "finance_lexicon.json")
CORPUS_REF_FREQ_PATH = os.path.join(REFERENCES_DIR, "corpus_ref_freq.json")

EXTRA_LEXICON = {}          # {(lang, word): {"domain": code, "freq": n, "status": ...}}
REF_FREQ_ZH = None          # corpus reference distribution (per language)
REF_FREQ_EN = None
LEXICON_LOAD_INFO = []      # load log (printed by scripts)


def load_finance_lexicon(path=None, min_freq=1):
    """
    Load the domain sense lexicon. With the default min_freq=1, both confirmed entries
    (freq >= merge threshold) and candidates (freq = 1) are loaded as weak pre-screening
    signals for domain anchoring; final judgment always belongs to the MIPVU annotation.
    Pass min_freq=2 to load confirmed entries only.
    """
    path = path or FINANCE_LEXICON_PATH
    if not os.path.isfile(path):
        return 0
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        LEXICON_LOAD_INFO.append(f"domain sense lexicon failed to load: {e}")
        return 0
    n = 0
    for e in data.get("entries", []):
        if int(e.get("freq", 0)) < min_freq:
            continue
        lang = e.get("lang")
        word = e.get("word")
        dom = e.get("basic_domain") or ""
        if lang in ("zh", "en") and word and dom in DOMAINS:
            key = (lang, word.lower() if lang == "en" else word)
            EXTRA_LEXICON[key] = {"domain": dom, "freq": e.get("freq"), "status": e.get("status")}
            n += 1
    if n:
        LEXICON_LOAD_INFO.append(f"domain sense lexicon loaded: {n} entries ({os.path.basename(path)}, freq>={min_freq})")
    return n


def load_corpus_ref_freq(path=None):
    """Load the corpus reference distribution (replaces the Wmatrix LL expected-frequency
    baseline; separate for zh and en)."""
    global REF_FREQ_ZH, REF_FREQ_EN
    path = path or CORPUS_REF_FREQ_PATH
    if not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        LEXICON_LOAD_INFO.append(f"corpus reference baseline failed to load: {e}")
        return False
    if data.get("zh"):
        REF_FREQ_ZH = {k: float(v) for k, v in data["zh"].items()}
    if data.get("en"):
        REF_FREQ_EN = {k: float(v) for k, v in data["en"].items()}
    if REF_FREQ_ZH or REF_FREQ_EN:
        LEXICON_LOAD_INFO.append(
            f"corpus reference baseline active ({os.path.basename(path)}; "
            f"zh {sum(REF_FREQ_ZH.values()) if REF_FREQ_ZH else 0:,} / "
            f"en {sum(REF_FREQ_EN.values()) if REF_FREQ_EN else 0:,} domain hits)")
        return True
    return False


def set_ref_freq(freq: dict, lang: str):
    """Set the reference distribution explicitly (takes priority over auto-loaded baselines)."""
    global REF_FREQ_ZH, REF_FREQ_EN
    freq = {k.upper(): float(v) for k, v in freq.items()}
    if lang == "zh":
        REF_FREQ_ZH = freq
    elif lang == "en":
        REF_FREQ_EN = freq


def _auto_load():
    """Silently try to load the domain-corpus artifacts under references/ at import
    time (plug-and-play)."""
    try:
        load_finance_lexicon()
        load_corpus_ref_freq()
    except Exception:
        pass


_auto_load()

# ---------------------------------------------------------------------------
# 5. Stopwords (for candidate-word pre-screening)
# ---------------------------------------------------------------------------
STOPWORDS_ZH = set("""
的 了 在 是 有 和 人 这 中 大 为 上 个 国 我 以 要 他 时 来 用 们 生 到 作 地 于 出 就
分 对 成 会 可 主 发 年 动 同 也 学 下 能 过 子 好 我们 自己 着 她 那 后 如 说 者 得 正 与
把 让 被 而 从 及 其 只 或 没 但 又 因 所 则 么 与 及 等 更 比 很 最 都 还 之 并 即 各 些 已
由于 通过 对于 因此 所以 然后 并且 而且 但是 因为 如果 虽然 然而 于是 因此 不仅 甚至 以及
一 二 三 四 五 六 七 八 九 十 不 每 某 各 该 本 此 几 多 少 全 半 另 诸 咱 呗 吧 呢 啊 吗
么 呀 哈 哦 嗯 诶 唉 哎 哟 哇 谁 什么 怎么 哪 为什么 什么 这些 那些 这里 那里 这个 那个
""".split())

STOPWORDS_EN = set("""
a an the of in to and is are was were be been being it its this that these those he she they
them his her their we us our you your i me my mine yours his hers its ours theirs for on with
as at by from or but not no nor so if then than too very can could will would shall should may
might must do does did done doing have has had having there here when where which who whom
whose what why how all any both each few more most other some such only own same s t don didn
won ll re ve d m o y up down out off over under again further once about against between into
through during before after above below am does because while until unless whether either
neither also just even ever never always often sometimes usually still yet get got get go goes
going went gone come comes came make makes made take takes taken say says said see seen saw
""".split())


# ---------------------------------------------------------------------------
# 6. Utilities
# ---------------------------------------------------------------------------
def _normalize_word(word: str) -> str:
    """Simple English word-form normalization (suffix stripping); Chinese left as-is."""
    w = word.lower()
    for suf in ("ies", "ves", "es", "s", "ed", "ing", "er", "est"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def lookup_domain(word: str, lang: str):
    """Look up the cue lexicon. lang: 'zh' | 'en'. Returns a USAS major-class code or None.
    Domain sense lexicon entries (finance_lexicon.json) take priority; the built-in
    21-class cue lexicon is consulted afterwards."""
    w = word.strip().lower()
    if lang == "en":
        extra = EXTRA_LEXICON.get(("en", w))
        if extra is None:
            extra = EXTRA_LEXICON.get(("en", _normalize_word(w)))
        if extra:
            return extra["domain"]
        for cand in {w, _normalize_word(w)}:
            for code, d in LEXICON.items():
                if cand in d["en"]:
                    return code
    else:
        extra = EXTRA_LEXICON.get(("zh", w))
        if extra:
            return extra["domain"]
        for code, d in LEXICON.items():
            if w in d["zh"]:
                return code
    return None


def domain_vector(code: str):
    """Map a USAS major class to a 21-dim one-hot vector."""
    keys = sorted(DOMAINS.keys())
    v = [0.0] * len(keys)
    v[keys.index(code)] = 1.0
    return v


def _cosine(u, v):
    num = sum(a * b for a, b in zip(u, v))
    du = sum(a * a for a in u) ** 0.5
    dv = sum(b * b for b in v) ** 0.5
    if du == 0 or dv == 0:
        return 0.0
    return num / (du * dv)


def cross_domain_distance(basic_domain: str, context_domain: str) -> float:
    """
    Vector distance from the basic-sense domain to the contextual domain (0-1; higher =
    more metaphorical). Hierarchical rules: same major class -> 0.25 (within-class drift);
    different classes -> 1 - affinity (default affinity 0.15; classic mapping pairs higher).
    """
    if not basic_domain or not context_domain:
        return 0.0
    b, c = basic_domain.strip().upper(), context_domain.strip().upper()
    if b not in DOMAINS or c not in DOMAINS:
        return 0.0
    if b == c:
        return 0.0
    if b[0] == c[0]:
        # different sub-positions within the same major class (reserved for extension)
        return SAME_BIG_CLASS_DISTANCE
    key = (b, c) if (b, c) in AFFINITY else (c, b)
    affinity = AFFINITY.get(key, DEFAULT_AFFINITY)
    return round(1.0 - affinity, 3)


def domain_similarity_score(basic_domain: str, context_domain: str) -> float:
    """Cosine-similarity view of the score (1 - distance), convenient for reports."""
    return round(1.0 - cross_domain_distance(basic_domain, context_domain), 3)


def distance_signal(score: float) -> str:
    """Turn the continuous distance into a three-level signal for MIPVU reference."""
    if score > THRESHOLD_STRONG:
        return "strong-cross-domain"
    if score >= THRESHOUND_WEAK:
        return "borderline"
    return "same-domain"


def domain_label(code: str) -> str:
    d = DOMAINS.get(code)
    if not d:
        return code or "?"
    return f"{code}: {d['name_zh']} / {d['name_en']}"


# ---------------------------------------------------------------------------
# 7. Wmatrix-style keyness (log-likelihood)
# ---------------------------------------------------------------------------
def keyness_ll(observed: dict, total_obs: int, ref_freq: dict = None, lang: str = None) -> list:
    """
    Compute the log-likelihood of the 21 semantic domains against a reference
    distribution (Rayson & Garside 2000).
    LL = 2 * sum o_i * ln(o_i / e_i) (accumulated only for domains with o_i > 0).
    observed: {domain_code: count} (lexicon-hit domain frequencies in the target text)
    Reference priority: explicit ref_freq argument > corpus baseline (corpus_ref_freq.json,
    by lang) > the generic approximate distribution DEFAULT_REF_FREQ.
    Returns a list of {domain, observed, expected, log_likelihood, overused}, sorted by LL
    descending.
    """
    import math
    if ref_freq is not None:
        ref = ref_freq
    elif lang == "zh" and REF_FREQ_ZH:
        ref = REF_FREQ_ZH
    elif lang == "en" and REF_FREQ_EN:
        ref = REF_FREQ_EN
    else:
        ref = DEFAULT_REF_FREQ
    total_ref = sum(ref.values())
    results = []
    total = max(total_obs, 1)
    for code in sorted(DOMAINS.keys()):
        o = observed.get(code, 0)
        ref_p = ref.get(code, 0.001) / total_ref
        e = total * ref_p
        ll = 2.0 * o * math.log(o / e) if (o > 0 and e > 0) else 0.0
        results.append({
            "domain": code,
            "observed": o,
            "expected": round(e, 2),
            "log_likelihood": round(ll, 2),
            "overused": o > e,
        })
    results.sort(key=lambda r: -r["log_likelihood"])
    return results
