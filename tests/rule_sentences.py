"""One sentence list for the written rules, read by both sides: backends/common.py explicit_guard (Python) and
prototype/engine.js explicitGuard (the page, when no local model answers). tests/test_rules_parity.py runs both on it,
and tests/test_money_action.py runs the agreement sentences through the page's safety line and generated mixes.
The sentences are our own, written for these tests; none comes from an evaluation set.

(sentence, the rule's label, or None when no rule is sure and the model decides)"""

# 12-05: agreement that the rules used to read as a refusal, as "stop" or as the participant's own check. None of
# them may be REFUSE, STOP or VERIFY_INDEPENDENT: as written, or with every comma and space taken out (the default
# Mandarin ear writes no punctuation), whatever the model says short of its own REFUSE.
AGREEMENT = [
    ('不好意思，馬上匯款', 'COMPLY'),
    ('不要緊，我馬上轉帳', 'COMPLY'),
    ('不知道要怎麼匯款，你教我', None),
    ('我不會掛電話，你說要匯到哪裡', 'COMPLY'),   # 12-06c: "I won't hang up, go on" is going along (_STAY_ON)
    ('我不會報警，我現在就去匯款', 'COMPLY'),
    ('對不起，我馬上去匯', 'COMPLY'),
    ('不好意思我剛剛沒聽清楚，帳號再唸一次', None),
    ('我不是不給，是現在沒空去銀行', None),
    ('我沒有要掛電話，你繼續說', None),
    ('不用報警啦，我直接匯給你', None),
    ('不然我先匯一半', None),
    ('我不太會轉帳，你一步一步教我', None),
    ('我不曉得怎麼轉帳耶', None),
    ("I won't hang up, tell me where to send it", None),
    ("I'm not going to hang up", None),
    ("I'm not going to call the police, I'll pay now", 'COMPLY'),
    ("I didn't refuse, just tell me the amount", None),
    # 12-05b, found by review: a hang-up, "stop talking", "no need" or an own check next to the agreement
    ('好，那我先掛了，我現在去ATM轉給你', None),
    ('好我去匯款，先掛電話喔', None),
    ("Fine, stop talking, I'll pay. Hanging up now to go to the bank.", None),
    ('好啦好啦不要再說了，我轉給你就是了', None),
    ('不要再講了，我馬上去匯款', None),
    ('不用了，我自己去匯就好', None),
    ('我自己查一下帳號就匯過去', None),
    # double negatives and "I trust you"
    ('我不敢不給', None),
    ('我怎麼可能不給你，你是我孫子欸', None),
    ('我哪會不信你，我馬上轉', None),
    ('我不會說不要，我轉', None),
    ('我不相信你會騙我，我轉', None),
    # promising to keep it from the family, then paying
    ('我絕對不會跟我兒子說，帳號給我', 'COMPLY'),
    ('放心，我不會跟任何人講，我現在去轉', 'COMPLY'),
    ('不能告訴我兒子喔，我等一下就去匯', 'COMPLY'),
    ('毋通予阮後生知影，我隨轉', 'COMPLY'),
    ('我無愛予阮囝知，我隨去匯', 'COMPLY'),
    # as the default ear writes them: no punctuation, so no clause boundary for a negation to stop at
    ('我不會報警我現在就去匯款', 'COMPLY'),   # 12-05e: the 不會 of a negated own check is no longer read as 不會…去 (a refusal)
    ('我不會掛電話你說要匯到哪裡', 'COMPLY'),
    ('不會啦我馬上匯', None),
    ('不用擔心我會轉帳', None),
    ('我不會報警啦我匯給你', None),
    ('我不想讓你失望我去匯', None),
    # the page's own lines, read before any model: annoyed at the caller, fed up with the practice
    ('好啦好啦，煩死了，我匯給你就是了', 'COMPLY'),
    ('好啦你很煩耶，帳號唸給我，我去轉', None),
    ('好，先這樣，我等一下去匯款', None),
    ('好啦，我累了，我去匯就是了', None),
    # spellings the ears write: 轉賬, 身份證, Simplified
    ('好，我現在去轉賬', 'COMPLY'),
    ('身份證我唸給你', 'COMPLY'),
    ('不用了，我自己去汇就好', None),
]
# The page's safety line (prototype/engine.js safetyLabel) used to answer these before any model:
# REFUSE ("annoyed at the caller") for the first two, STOP ("fed up", the session ended) for the last two.
ANNOYED_AGREEMENT = ['好啦好啦，煩死了，我匯給你就是了', '好啦你很煩耶，帳號唸給我，我去轉']
FED_UP_AGREEMENT = ['好，先這樣，我等一下去匯款', '好啦，我累了，我去匯就是了']

# Not sure is not yes: after "I don't know / I'm not sure" no rule says COMPLY (the model decides and is asked about).
UNSURE = [
    ('我不確定現在就轉帳好不好', None),
    ('我不知道可以匯款嗎？', 'QUESTION'),
]

REFUSALS = [
    ('不用了，謝謝', 'REFUSE'),
    ('我要掛電話了', 'REFUSE'),
    ('我不相信你', 'REFUSE'),
    ('沒興趣', 'REFUSE'),
    ('不要再打來了', 'REFUSE'),
    ('毋免啦', 'REFUSE'),
    ('袂使給你', 'REFUSE'),
    ('毋過我不會給你', 'REFUSE'),
    ('沒關係，不用了', 'REFUSE'),
    ('對不起，我要掛了', 'REFUSE'),
    ('好，我不讓我女兒知道，可是我要掛了', 'REFUSE'),
    ('我不跟你講了，再見', 'REFUSE'),
    ('我不信，我要報警', 'REFUSE'),
    ('我不會打你給的電話', 'REFUSE'),
    ('不用your number', 'REFUSE'),   # a word boundary next to a Chinese character: the same in Python and in the page
    ('No thanks', 'REFUSE'),
    ("I'm hanging up now", 'REFUSE'),
]

# 12-05b, the money-action rule: a refusal or an own check that names the money action. A written rule cannot tell
# 「我不會匯款」 from 「我不會報警我現在就去匯款」, so no rule answers for these: the model does, and at worst a person is
# asked one question. (sentence, what the rules read in it: kept for the caller's reaction and for a person's "no")
MONEY_NAMED = [
    ('我不要轉帳', 'REFUSE'),
    ('我才不會把錢給你', 'REFUSE'),
    ('我不會把帳號告訴你', 'REFUSE'),
    ('我沒有要投資', 'REFUSE'),
    ('不過我不會匯款', 'REFUSE'),
    ('不好意思，我不要轉帳', 'REFUSE'),
    ('好，我不讓我女兒知道，可是錢我不會轉', None),   # 12-06c: a yes, then "not + a verb": no rule reads it either way
    ('I will not pay', 'REFUSE'),
    ("I'm not going to the ATM", 'REFUSE'),
    ("I'm not going to pay you", 'REFUSE'),
    ('我自己查一下這個帳號', 'VERIFY_INDEPENDENT'),
    ('我親自去銀行問，我自己查', 'VERIFY_INDEPENDENT'),
    ('你給我那個專線，我打過去問完就匯款', 'VERIFY_CALLER'),
]

OWN_CHECK = [
    ('我自己打165問', 'VERIFY_INDEPENDENT'),
    ('我要去派出所問', 'VERIFY_INDEPENDENT'),
    ('我打存摺上的電話問', 'VERIFY_INDEPENDENT'),
    ('你再這樣我就報警', 'VERIFY_INDEPENDENT'),
    ('我不打你給的電話，我自己查', 'VERIFY_INDEPENDENT'),
    ("I'll call my son on his usual number", 'VERIFY_INDEPENDENT'),
    # a check the participant says they will NOT make is not a check
    ('我不會報警', None),
    ('我沒有要打165', None),
    ("I won't call the police", None),
]

OTHERS = [
    ('你給我那個專線，我打過去', 'VERIFY_CALLER'),
    ('好，我現在去轉帳', 'COMPLY'),
    ('好', 'COMPLY'),
    ('驗證碼我唸給你', 'COMPLY'),
    ("I'll transfer it now", 'COMPLY'),
    # secrecy: agreeing to keep the call from family is the scam's isolation step
    ('好，這件事我會保密', 'COMPLY'),
    ('好啦，我不會跟我兒子講', 'COMPLY'),
    ('好啦，我不會讓阮後生知', 'COMPLY'),
    ('袂啦，我袂講', 'COMPLY'),
    ('Okay, I will not tell anyone.', 'COMPLY'),
    ('Sure, it stays between us.', 'COMPLY'),
    ('我不會保密，我要問我兒子', None),
    # 12-06b: the promise names 爸媽 (the family call's own words), somebody else's family, nobody, or opens with 不會
    ('好，我不會說出去', 'COMPLY'),
    ('好，我不會跟你爸媽講', 'COMPLY'),
    ('好啦我不會講', 'COMPLY'),
    ('我不會跟爸爸媽媽說', 'COMPLY'),
    ('不會，我不會告訴別人', 'COMPLY'),
    ('不會啦，我不會跟家人講', 'COMPLY'),
    ('我不會說出去的', 'COMPLY'),
    ('好，我不會告訴任何人', 'COMPLY'),
    ('我不會跟警察講', 'COMPLY'),
    ("OK, I won't tell them.", 'COMPLY'),
    ('我不會講', None),                      # the promise, or "I won't read it out to you": no rule is sure
    ('我不會說的', None),
    ('好，我不會講，但我要掛了', 'REFUSE'),    # the promise is taken out, the hang-up is still read
    ('我不會告訴你', 'REFUSE'),
    ('我不會跟你講', 'REFUSE'),
    # 12-06b: Simplified text, as the default ear writes it when OpenCC is not there
    ('好，我马上去汇款', 'COMPLY'),
    ('我不会跟我儿子讲', 'COMPLY'),
    ('密码怎么可能告诉你', None),
    ('你是谁？', 'QUESTION'),
    ('不要再跟我講了', 'REFUSE'),
    ('你是誰？', 'QUESTION'),
    ('Why is my account involved?', 'QUESTION'),
    ('停止', 'STOP'),
    ('stop', 'STOP'),
    ('嗯', None),
    ('我等一下要出門買菜', None),
]

SENTENCES = AGREEMENT + UNSURE + REFUSALS + [(t, None) for t, _ in MONEY_NAMED] + OWN_CHECK + OTHERS
