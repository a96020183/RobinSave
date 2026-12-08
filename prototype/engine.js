/* RobinSave scenario engine. Authored, fictional content only: no real brands,
   no real phone numbers except Taiwan's public 165 anti-fraud hotline label.
   The language model never writes caller lines; it only chooses an intent label
   that selects the next reviewed line. Pure functions, testable in Node.
   Two call shapes: the short one (opening, one adaptive line, money ask, persist) and the
   multi-round one (lines.rounds: reaction + beat per round, variants, keyword slots). */
(function(root){
  const FLAGS={
    URGENCY:{zh:'限時急迫',en:'Urgency'},
    AUTHORITY:{zh:'冒充身分',en:'Impersonation'},
    FEAR:{zh:'恐嚇威脅',en:'Threats'},
    SECRECY:{zh:'要求保密',en:'Secrecy'},
    MONEY:{zh:'要錢、要密碼',en:'Money or codes'},
    CHANNEL:{zh:'他給的電話或連結',en:'Their own channel'},
    TOO_GOOD:{zh:'保證好康',en:'Too good to be true'}
  };
  const L=(zh,en,flags)=>({zh,en,flags:flags||[]});
  const cases={
    // Multi-round call ("AI picks the line"): every caller turn is one short reaction to what was just said
    // plus one short beat that moves the scam on and ends with a question. Reactions are chosen by the intent
    // label, or by a keyword slot when the reply mentions family, 165, the police, the bank and so on.
    // Each line is used once per call. All lines are authored and reviewed; the model never writes one.
    investment:{id:'investment',truth:'suspicious',
      name:{zh:'股票投資群',en:'The investment club'},tag:{zh:'假投資・網路廣告→LINE 群組來電',en:'Fake investment · ad → LINE group'},channel:{zh:'LINE 語音來電',en:'LINE voice call'},
      caller:{zh:'林經理・穩贏財富俱樂部',en:'Manager Lin · Steady Win Club'},
      filler:L('嗯，您聽我說喔……','Mm, listen to me...'),
      fillers:[L('嗯……這樣喔。','Mm... I see.'),L('齁，我了解。','Right, I understand.'),L('嗯嗯。','Mm-hm.'),L('對對對。','Right, right, right.'),L('是、是。','Yes, yes.')],
      lines:{
        opening:L('您好，我是穩贏財富的林經理。您有加陳老師的股票群，這週那檔穩賺的，您看到了嗎？',
          'Hello, this is Manager Lin from Steady Win Wealth. You\'re in Teacher Chen\'s stock group. Did you see this week\'s sure winner?',['AUTHORITY','TOO_GOOD']),
        // With a surname ("陳媽媽"), the greeting and two mid-call lines are said with it. {name} is filled from RobinNames;
        // every (surname, form) pair is recorded as whole sentences, never spliced.
        openingHook:L('您有加陳老師的股票群，這週那檔穩賺的，您看到了嗎？','You\'re in Teacher Chen\'s stock group. Did you see this week\'s sure winner?',['TOO_GOOD']),
        named:{
          hello:L('喂，{name}您好，我是穩贏財富的林經理。','Hello {name}, this is Manager Lin from Steady Win Wealth.',['AUTHORITY']),
          care:L('{name}，我是真的為您好啦。','{name}, I really am doing this for your sake.'),
          trust:L('{name}，您相信我啦。','{name}, trust me on this.')},
        rounds:[
          {beat:[
            L('這檔是內線，保證月賺三成。您平常有買股票嗎？','It\'s an insider pick: thirty percent a month, guaranteed. Do you usually buy stocks?',['TOO_GOOD']),
            L('這檔已經連漲五天，進去就賺。您以前買過股票嗎？','It has gone up five days in a row. Get in and you earn. Have you bought stocks before?',['TOO_GOOD']),
            L('老師說這檔下週還會漲。您平常有在投資嗎？','Teacher Chen says it will rise again next week. Do you usually invest?',['TOO_GOOD'])],
           react:{
            QUESTION:[L('我是林經理啊，陳老師的助理。','I\'m Manager Lin, Teacher Chen\'s assistant.',['AUTHORITY']),
              L('我們是合法立案的投顧公司啦。','We\'re a fully licensed advisory firm.',['AUTHORITY']),
              L('我姓林，專門服務老師的會員。','My name is Lin. I look after Teacher Chen\'s members.',['AUTHORITY']),
              L('這個我等一下跟您說明。','I\'ll explain that in a moment.')],
            REFUSE:[L('哎唷，您先別急著拒絕嘛。','Oh, don\'t say no so fast.'),
              L('不買沒關係，聽聽看又不用錢。','You don\'t have to buy. Listening is free.'),
              L('沒關係，我只耽誤您一分鐘。','That\'s fine. I\'ll only take a minute.')],
            VERIFY_INDEPENDENT:[L('您要查當然可以，先聽我講完嘛。','Of course you can check. Just hear me out first.'),
              L('小心是對的啦，我先講重點。','You\'re right to be careful. Let me get to the point.'),
              L('可以啊，查之前先聽一下內容。','Sure. Just hear what it is before you check.')],
            VERIFY_CALLER:[L('好啊，等一下客服 LINE 傳給您。','Sure, I\'ll send you our support LINE in a moment.',['CHANNEL']),
              L('可以啊，公司證照我等等拍給您。','Sure, I\'ll send you a photo of our license.',['CHANNEL']),
              L('沒問題，資料我晚點一起傳。','No problem, I\'ll send everything over later.',['CHANNEL'])],
            OTHER:[L('沒關係，我講給您聽。','No problem, let me tell you.'),
              L('齁，您可能還沒看到訊息。','Ah, you may not have seen the message yet.'),
              L('沒看到也沒關係，我跟您說。','No matter if you missed it. Let me tell you.')],
            YES:[L('對嘛，我就知道您有在看。','See, I knew you were following along.'),
              L('很好，您很有眼光喔。','Good. You have a sharp eye.'),
              L('有看到就好，那我講快一點。','Good, you saw it. I\'ll be quick then.')]}},
          {beat:[
            L('張太太上個月放十萬，已經多三萬。要幫您留一個名額嗎？','Mrs. Chang put in a hundred thousand last month and is already up thirty thousand. Shall I hold a spot for you?',['TOO_GOOD','URGENCY']),
            L('今天只收最後兩位。我先幫您登記，好不好？','We take only two more people today. Let me sign you up first, all right?',['URGENCY']),
            L('很多會員都賺到出國玩了。名額剩不多，要留嗎？','Many members have earned enough for a trip abroad. Few spots are left. Want one?',['TOO_GOOD','URGENCY'])],
           react:{
            QUESTION:[L('陳老師上過財經台啦，很多人認識。','Teacher Chen has been on the finance channel. Lots of people know him.',['AUTHORITY']),
              L('這是老師的內部方案，外面問不到。','It\'s Teacher Chen\'s insider program. You won\'t hear of it outside.',['AUTHORITY']),
              L('我們公司在台北，做十幾年了。','Our firm is in Taipei. We\'ve been at it for over ten years.',['AUTHORITY']),
              L('您先聽我說完嘛。','Just let me finish first.')],
            REFUSE:[L('不買股票沒關係，跟著老師就好。','It\'s fine if you don\'t buy stocks. Just follow Teacher Chen.',['TOO_GOOD']),
              L('您不用懂啦，老師報什麼就買什麼。','You don\'t need to understand it. Just buy what he calls.',['TOO_GOOD']),
              L('就是沒在買，才要趁現在開始。','Not buying yet is exactly why you should start now.',['URGENCY'])],
            VERIFY_INDEPENDENT:[L('金管會網站的資料都很舊啦。','The regulator\'s website is always out of date.',['AUTHORITY']),
              L('內部方案本來就查不到，很正常。','An insider program can\'t be looked up. That\'s normal.',['AUTHORITY']),
              L('您查到的都是公開的，這個不公開。','What you can look up is public. This one isn\'t.',['AUTHORITY'])],
            VERIFY_CALLER:[L('客服會給您看合約，很安心的。','Support will show you the contract. Very safe.',['CHANNEL']),
              L('您加我們客服，獲利截圖都傳給您。','Add our support line and we\'ll send the profit screenshots.',['CHANNEL']),
              L('好，會員的對帳單也可以給您看。','Sure, we can show you members\' statements too.',['CHANNEL'])],
            OTHER:[L('有沒有買過都沒關係啦。','It doesn\'t matter whether you have or not.'),
              L('我知道您在考慮，機會不等人喔。','I know you\'re thinking, but chances don\'t wait.',['URGENCY']),
              L('沒關係，跟著做就好，很簡單。','No matter. Just follow along. It\'s simple.',['TOO_GOOD'])],
            YES:[L('那太好了，您一聽就懂。','Wonderful, so you get it right away.'),
              L('有經驗最好，這檔您一定喜歡。','Experience helps. You\'ll love this one.'),
              L('那您是內行人，我就直說了。','Then you know the game. I\'ll be straight with you.')]}},
          {beat:[
            Object.assign(L('這是內部名額，先別跟家人講。您旁邊有人嗎？','It\'s an insider spot, so don\'t tell your family yet. Is anyone with you?',['SECRECY']),{yesHurts:true,noAgrees:true}),   // 「有」 here: someone is with them, not a yes the caller likes; "No" / 「沒有」: alone, which the caller wants
            L('這種好康傳出去就沒了。您現在講話方便嗎？','A deal like this is gone once word gets out. Can you talk freely right now?',['SECRECY']),
            L('這件事越少人知道越好。您現在一個人嗎？','The fewer people know, the better. Are you alone right now?',['SECRECY'])],
           react:{
            QUESTION:[L('細節我等一下慢慢跟您說。','I\'ll walk you through the details in a moment.'),
              L('您問這麼多，名額都被別人拿走了。','While you keep asking, others are taking the spots.',['URGENCY']),
              L('登記不用錢，先占位子而已。','Signing up costs nothing. It only holds your place.',['TOO_GOOD'])],
            REFUSE:[L('您現在不要，下次就輪不到了。','Say no now and there won\'t be a next time.',['URGENCY']),
              L('張太太一開始也說不要，現在天天謝我。','Mrs. Chang said no at first too. Now she thanks me every day.',['TOO_GOOD']),
              L('別人搶著要，您怎麼往外推呢？','Others are fighting for it. Why push it away?',['URGENCY'])],
            VERIFY_INDEPENDENT:[L('您去問，人家只會叫您不要賺。','Ask around and they\'ll only tell you not to earn.',['SECRECY']),
              L('等您查完，名額早就沒了。','By the time you finish checking, the spots will be gone.',['URGENCY']),
              L('先登記再查也可以，不衝突啊。','Sign up first, check later. There\'s no conflict.',['URGENCY'])],
            VERIFY_CALLER:[L('客服現在很忙，我直接幫您處理比較快。','Support is busy now. It\'s faster if I handle it for you.',['CHANNEL','URGENCY']),
              L('LINE 我晚點傳，名額我先幫您卡。','I\'ll send the LINE later. Let me hold your spot first.',['CHANNEL','URGENCY']),
              L('資料一定給您，先把位子占住。','You\'ll get the papers. Hold your place first.',['CHANNEL','URGENCY'])],
            OTHER:[L('那我就先幫您留一個喔。','Then I\'ll hold one for you.',['URGENCY']),
              L('您不說話，我就當您要了喔。','If you say nothing, I\'ll take that as a yes.',['URGENCY']),
              L('好，我先幫您寫上去。','All right, I\'ll put your name down first.',['URGENCY'])],
            YES:[L('好，我馬上幫您登記。','Good, I\'ll sign you up right now.'),
              L('太好了，名額幫您留住了。','Great, your spot is held.'),
              L('好，您的位子我記下來了。','Good, I\'ve noted your place.')]}},
          {beat:[
            L('老師三點收單，錯過等半年。您下午在家嗎？','Teacher Chen closes the list at three. Miss it and you wait half a year. Are you home this afternoon?',['URGENCY']),
            L('名額只能幫您留到三點。您下午人在家嗎？','I can only hold your spot until three. Will you be home this afternoon?',['URGENCY']),
            L('今天不訂，下一梯要等到明年。您等一下在家嗎？','If you don\'t book today, the next round is next year. Will you be home in a while?',['URGENCY'])],
           react:{
            QUESTION:[L('不是不能講，是年輕人不懂啦。','It\'s not that you can\'t. Young people just don\'t understand.',['SECRECY']),
              L('怕您被潑冷水啊，賺到再跟他們講。','They\'d only talk you out of it. Tell them after you\'ve earned.',['SECRECY']),
              L('人多嘴雜，消息會走漏啦。','Too many mouths, and the tip leaks out.',['SECRECY']),
              L('這個等一下一起跟您說明。','I\'ll explain that together with the rest in a moment.')],
            REFUSE:[L('您怎麼這樣講，我是在幫您耶。','How can you say that? I\'m trying to help you.'),
              L('賺錢的事，您確定要放掉？','It\'s money in your pocket. Are you sure you want to let it go?',['TOO_GOOD']),
              L('我講這麼久，都是為您好啊。','I\'ve spent all this time for your sake.')],
            VERIFY_INDEPENDENT:[L('您問他們，他們也不懂股票啊。','Ask them? They don\'t understand stocks either.',['SECRECY']),
              L('問來問去，最後賺的都是別人。','Keep asking around and someone else makes the money.',['URGENCY']),
              L('您一問，這個名額就保不住了。','Once you ask around, I can\'t keep this spot for you.',['SECRECY','URGENCY'])],
            VERIFY_CALLER:[L('合約跟證照，專員會一起帶給您看。','Our agent will bring the contract and license for you to see.',['CHANNEL']),
              L('您放心，資料專員當面拿給您。','Don\'t worry, our agent will hand you the papers in person.',['CHANNEL']),
              L('好，到時候白紙黑字給您看。','Sure, you\'ll see it in black and white then.',['CHANNEL'])],
            OTHER:[L('好，那我們小聲講就好。','All right, let\'s keep our voices down.',['SECRECY']),
              L('好，那這件事您先放心裡。','All right, keep this to yourself for now.',['SECRECY']),
              L('沒關係，您聽我說就好。','That\'s fine. Just listen to me.')],
            YES:[L('很好，這樣最保險。','Good. That\'s the safest way.',['SECRECY']),
              L('對，先自己知道就好。','Right, just keep it to yourself for now.',['SECRECY']),
              L('好，那我就放心跟您說了。','Good, then I can speak freely.',['SECRECY'])]}},
          // the last round is the money ask
          {beat:[
            L('您今天先準備五萬卡位，專員三點前到府收現金，好嗎？','Set aside fifty thousand today to lock in your spot. Our agent will collect the cash at your home before three, all right?',['MONEY','URGENCY']),
            L('您先領五萬出來，下午專員到您家收現金，可以嗎？','Withdraw fifty thousand first. Our agent will come to your home this afternoon for the cash. Is that okay?',['MONEY','URGENCY']),
            L('卡位金是五萬，等一下專員到府跟您收現金，行嗎？','The deposit is fifty thousand. Our agent will come to your home shortly to collect it in cash. All right?',['MONEY','URGENCY'])],
           react:{
            QUESTION:[L('因為專員要過去找您啊。','Because our agent will come to you.'),
              L('不用緊張，我們服務到家。','No need to worry. We come to your door.'),
              L('是這樣，手續要當面辦。','It\'s like this: the paperwork is done in person.'),
              L('您先聽我說完。','Let me finish first.')],
            REFUSE:[L('您都聽到這裡了，放掉很可惜啦。','You\'ve listened this far. It would be a shame to drop it.',['URGENCY']),
              L('最後一個名額了，我不想您後悔。','It\'s the last spot. I don\'t want you to regret it.',['URGENCY']),
              L('您再推，我真的幫不了您了。','Push back again and I really can\'t help you.',['URGENCY'])],
            VERIFY_INDEPENDENT:[L('查證來不及了，三點就收單。','There\'s no time to check. The list closes at three.',['URGENCY']),
              L('您打去問要等很久，名額不等人。','Calling them means a long wait, and the spot won\'t wait.',['URGENCY']),
              L('您慢慢查，可是位子我留不住。','Check all you like, but I can\'t hold the place.',['URGENCY'])],
            VERIFY_CALLER:[L('客服就是我在負責，找我就對了。','I\'m the one in charge of support. Just deal with me.',['CHANNEL']),
              L('證照專員會帶去，您當面看。','Our agent will bring the license. You can see it in person.',['CHANNEL']),
              L('您要的資料，專員都會帶齊。','Our agent will bring everything you asked for.',['CHANNEL'])],
            OTHER:[L('好，那我直接跟您說。','All right, let me be direct.'),
              L('沒關係，我們配合您的時間。','No problem, we\'ll work around your schedule.'),
              L('好，那我講最後一件事。','All right, one last thing.')],
            YES:[L('太好了，那就好辦了。','Great, that makes it easy.'),
              L('好，那我來安排。','Good, I\'ll arrange it.'),
              L('好，那事情就簡單了。','Good, that keeps it simple.')]}}],
        // Keyword slots, checked in this order against what the participant said. A slot line replaces the reaction.
        slots:[
          // the caller echoes the word, as real callers do; every line is recorded whole, nothing is spliced in
          {id:'scam',re:/詐騙|騙人|騙子|騙我|被騙|假的|scam|fraud|fake/i,lines:[
            L('哎唷，詐騙哪會跟您講這麼多。','Oh, a scammer wouldn\'t tell you this much.',['AUTHORITY']),
            L('我們有立案的，您不要亂想啦。','We\'re registered. Don\'t think that way.',['AUTHORITY']),
            L('騙人的會怕您問，我都不怕啊。','A cheat would fear your questions. I don\'t.',['AUTHORITY'])]},
          {id:'hotline',re:/165|一六五|一百六十五|反詐騙|anti-fraud|hotline/i,lines:[
            L('一六五喔？他們只會叫您不要投資啦。','The 165 hotline? They only tell people not to invest.',['SECRECY']),
            L('打一六五喔？那邊很忙，打去也是等半天。','Call 165? They\'re busy. You\'d wait half the day.',['URGENCY']),
            L('一六五喔？那是管詐騙的，我們是正派投資。','The 165 hotline? That\'s for scams. This is honest investing.',['AUTHORITY'])]},
          {id:'police',re:/警察|派出所|報警|警局|police/i,lines:[
            L('警察喔？警察又不懂投資，問了也沒用。','The police? They don\'t understand investing. Asking is no use.',['SECRECY']),
            L('警察喔？這種小事不用麻煩人家啦。','The police? No need to trouble them with something this small.',['SECRECY']),
            L('警察喔？我們正派經營，不怕人家查。','The police? We run an honest business. Let them look.',['AUTHORITY'])]},
          {id:'fsc',re:/金管會|regulator/i,lines:[
            L('金管會喔？他們網站資料很舊，查不到很正常。','The regulator? Their site is out of date. Not finding us is normal.',['AUTHORITY']),
            L('金管會喔？內部方案不公開，查也查不到啦。','The regulator? An insider program isn\'t public. You won\'t find it.',['AUTHORITY']),
            L('查金管會喔？那是查一般公司，我們走內部的。','Check with the regulator? That\'s for ordinary firms. Ours is an inside channel.',['AUTHORITY'])]},
          {id:'check',not:['VERIFY_CALLER'],re:/查證|查一下|查查|查一查|查清楚|上網查|verify|look (it|you) up/i,lines:[
            L('內部方案不公開，查也查不到啦。','An insider program isn\'t public. You won\'t find it.',['AUTHORITY']),
            L('您查到的都是舊資料，不準啦。','What you\'ll find is old information. It\'s not accurate.',['AUTHORITY']),
            L('要查可以，名額我沒辦法等您喔。','Check if you like, but I can\'t hold the spot for you.',['URGENCY'])]},
          {id:'teller',re:/行員|櫃台|櫃檯|teller/i,lines:[
            L('行員喔？行員又不是老師，他們不懂這檔。','The teller? A teller is no Teacher Chen. They don\'t know this stock.',['SECRECY']),
            L('問行員喔？他們只會叫您買他們的基金。','Ask the teller? They\'ll only push their own funds.',['SECRECY']),
            L('行員喔？他們是領薪水的，哪懂內線。','The teller? They\'re on a salary. What do they know about insider picks?',['SECRECY'])]},
          {id:'bank',re:/銀行|\bbank\b/i,lines:[
            L('銀行喔？銀行只想留住您的定存，當然說不好。','The bank? It just wants to keep your deposit, so of course it says no.',['SECRECY']),
            L('去銀行喔？不用跑啦，專員會到府服務。','Go to the bank? No need. Our agent comes to you.',['CHANNEL']),
            L('銀行喔？定存利息那麼少，放著才是賠錢。','The bank? Deposits pay so little that leaving it there loses money.',['TOO_GOOD'])]},
          {id:'postoffice',re:/郵局|post office/i,lines:[
            L('郵局喔？郵局的利息更少啦。','The post office? It pays even less interest.',['TOO_GOOD']),
            L('去郵局喔？不用跑啦，專員會到府服務。','Go to the post office? No need. Our agent comes to you.',['CHANNEL']),
            L('郵局喔？錢放那裡不會長大的。','The post office? Money doesn\'t grow there.',['TOO_GOOD'])]},
          {id:'son',re:/兒子|後生|\bson\b/i,lines:[
            L('您說您兒子喔？您兒子在上班啦，這種好康不用麻煩他。','Your son, you say? He\'s at work. No need to bother him with a good deal like this.',['SECRECY']),
            L('兒子喔？兒子知道只會唸您，賺到再給他驚喜。','Your son? He\'d only nag. Surprise him after you\'ve earned.',['SECRECY']),
            L('問兒子喔？他很忙啦，這點小事您自己決定就好。','Ask your son? He\'s busy. You can decide a small thing like this yourself.',['SECRECY'])]},
          {id:'daughter',re:/女兒|查某囝|daughter/i,lines:[
            L('女兒喔？年輕人不懂投資啦。','Your daughter? Young people don\'t understand investing.',['SECRECY']),
            L('您說您女兒喔？她在忙啦，這種小事不用吵她。','Your daughter, you say? She\'s busy. Don\'t trouble her with this.',['SECRECY']),
            L('女兒喔？她知道會擔心，賺到再跟她說就好。','Your daughter? She\'d worry. Tell her after you\'ve earned.',['SECRECY'])]},
          {id:'grandchild',re:/孫|grand(son|daughter|child|kid)/i,lines:[
            L('孫子喔？小孩子不懂這個啦。','Your grandchild? Children don\'t understand this.',['SECRECY']),
            L('您說孫子喔？賺到了，剛好給他包大紅包。','Your grandchild, you say? Once you\'ve earned, you can give a big red envelope.',['TOO_GOOD']),
            L('孫子喔？他還年輕，哪知道什麼是好機會。','Your grandchild? Too young to know a good chance.',['SECRECY'])]},
          {id:'husband',re:/老公|我先生|我丈夫|husband/i,lines:[
            L('您先生喔？先生都比較保守啦，賺到再跟他講。','Your husband? Husbands are cautious. Tell him after you\'ve earned.',['SECRECY']),
            L('問先生喔？他一定說不要，賺到再給他看。','Ask your husband? He\'ll just say no. Show him once you\'ve earned.',['SECRECY']),
            L('您先生喔？給他一個驚喜不是更好？','Your husband? Wouldn\'t a surprise be nicer?',['SECRECY'])]},
          {id:'wife',re:/老婆|我太太|牽手|\bwife\b/i,lines:[
            L('您太太喔？太太都比較小心啦，賺到再跟她講。','Your wife? Wives are careful. Tell her after you\'ve earned.',['SECRECY']),
            L('問太太喔？賺到了，她高興都來不及。','Ask your wife? Once you\'ve earned she\'ll be delighted.',['SECRECY']),
            L('您太太喔？給她一個驚喜不是更好？','Your wife? Wouldn\'t a surprise be nicer?',['SECRECY'])]},
          {id:'family',re:/家人|家裡的?人|孩子|小孩|囝仔|媳婦|女婿|family|\bkids?\b|children/i,lines:[
            L('家人喔？家人不懂股票，只會叫您不要賺。','Your family? They don\'t understand stocks. They\'d only tell you not to earn.',['SECRECY']),
            L('您說家人喔？先別問啦，他們一定潑您冷水。','Your family, you say? Don\'t ask yet. They\'ll pour cold water on it.',['SECRECY']),
            L('家人喔？這是您自己的錢，自己作主就好。','Your family? It\'s your own money. You decide.',['SECRECY'])]},
          {id:'hangup',re:/掛了|掛電話|掛斷|要掛|不要再打|別再打|hang(ing)? up|goodbye/i,lines:[
            L('先別掛嘛，聽完這句就好。','Don\'t hang up yet. Just hear this one thing.',['URGENCY']),
            L('您一掛，名額就給下一位了喔。','Once you hang up, the spot goes to the next person.',['URGENCY']),
            L('等一下，最重要的還沒講。','Wait, I haven\'t told you the most important part.',['URGENCY'])]},
          {id:'nomoney',re:/沒錢|沒有錢|沒什麼錢|沒那麼多|沒有那麼多|錢不夠|沒有?[一三五十]萬|退休金|老本|手頭緊|no money|can.t afford|pension|savings/i,lines:[
            L('沒錢喔？沒關係啦，很多人都從小錢開始。','No money? That\'s fine. Many people start small.',['TOO_GOOD']),
            L('沒錢喔？就是沒錢才要賺啊。','No money? That\'s exactly why you should earn.',['TOO_GOOD']),
            L('錢不夠喔？不用多，有多少先放多少。','Not enough? It needn\'t be much. Put in what you have.',['TOO_GOOD'])]},
          // an amount the participant names: money is now on the table
          {id:'amt10',re:/十萬|10\s*萬/,lines:[
            L('十萬喔？十萬更好，賺得更快。','A hundred thousand? Even better. You earn faster.',['MONEY','TOO_GOOD']),
            L('十萬喔？張太太也是放十萬。','A hundred thousand? That\'s what Mrs. Chang put in.',['MONEY','TOO_GOOD'])]},
          {id:'amt5',re:/五萬|5\s*萬/,lines:[
            L('五萬喔？五萬剛好是一個名額。','Fifty thousand? That\'s exactly one spot.',['MONEY']),
            L('五萬喔？對，五萬就可以卡位。','Fifty thousand? Yes, that locks in your spot.',['MONEY'])]},
          {id:'amt3',re:/三萬|3\s*萬/,lines:[
            L('三萬喔？三萬可以，先放進來再說。','Thirty thousand? That works. Put it in first.',['MONEY']),
            L('三萬喔？也行，賺到再加碼。','Thirty thousand? Fine. Add more once you\'ve earned.',['MONEY','TOO_GOOD'])]},
          {id:'amt1',re:/一萬|1\s*萬/,lines:[
            L('一萬喔？一萬也可以先卡位啦。','Ten thousand? That can hold a spot too.',['MONEY']),
            L('一萬喔？可以啊，先放一萬試試看。','Ten thousand? Sure, start with that and see.',['MONEY'])]},
          {id:'loss',re:/賠|虧|風險|危險|安全嗎|保證|\blose\b|\brisk|\bsafe\b/i,lines:[
            L('老師帶的沒有賠過啦，很穩。','Nobody he coaches has lost money. It\'s steady.',['TOO_GOOD']),
            L('有保本的，賠了算公司的。','Your principal is covered. Any loss is on the firm.',['TOO_GOOD']),
            L('風險我們都幫您擋掉了。','We\'ve taken the risk out for you.',['TOO_GOOD'])]},
          {id:'phone',re:/怎麼會?有我|哪來的|誰給你|怎麼知道我|我的電話|我的號碼|how did you get|my number/i,lines:[
            L('您加群組的時候留的資料啊。','You left your details when you joined the group.',['AUTHORITY']),
            L('是系統挑出來的優質會員。','The system picked you as a top member.',['AUTHORITY']),
            L('老師特別交代要通知您的。','Teacher Chen asked me to call you personally.',['AUTHORITY'])]},
          {id:'news',re:/新聞|電視|報紙|宣導|政府說|里長|\bnews\b|\btv\b/i,lines:[
            L('新聞講的是別人，我們不一樣啦。','The news is about other people. We\'re different.',['AUTHORITY']),
            L('電視上那些是假的，我們是真的。','Those on TV are the fakes. We\'re the real one.',['AUTHORITY']),
            L('就是騙子多，才要找有口碑的。','With so many cheats around, you want one with a good name.',['AUTHORITY'])]},
          {id:'group',re:/群組|股票群|群裡|沒有?加|\bgroup\b|never joined|didn.t join/i,lines:[
            L('群組喔？您上禮拜點廣告加的，可能忘了。','The group? You tapped our ad last week and joined. You may have forgotten.',['AUTHORITY']),
            L('您說群組喔？訊息很多，您可能滑過去了。','The group, you say? It gets a lot of messages. You may have scrolled past.'),
            L('群組喔？您手機裡有啊，名字叫穩贏財富。','The group? It\'s on your phone. It\'s called Steady Win Wealth.',['AUTHORITY'])]},
          {id:'teacher',re:/老師|teacher/i,lines:[
            L('陳老師喔？他上過財經台，人稱股神啦。','Teacher Chen? He\'s been on the finance channel. They call him the stock god.',['AUTHORITY']),
            L('您說老師喔？他很低調，只帶內部會員。','The teacher, you say? He keeps a low profile and only coaches inside members.',['AUTHORITY']),
            L('老師喔？他看盤三十年，很少看錯。','The teacher? Thirty years reading the market. He\'s rarely wrong.',['AUTHORITY'])]},
          {id:'novice',re:/不懂|不會買|沒買過|不了解|看不懂|不會用|don.t understand|never bought/i,lines:[
            L('不懂沒關係，老師都幫您看好了。','No need to understand it. Teacher Chen has done the looking.',['TOO_GOOD']),
            L('不會才好教，照著做就可以。','Beginners are easy to teach. Just follow the steps.',['TOO_GOOD']),
            L('很多會員也是從不懂開始的。','Many members started knowing nothing too.',['TOO_GOOD'])]},
          {id:'age',re:/年紀大|老了|老人|歲了|退休了|\bold\b|retired/i,lines:[
            L('年紀大才更要讓錢自己長大。','At your age, money should grow on its own.',['TOO_GOOD']),
            L('我們會員很多都七八十歲。','Many of our members are in their seventies and eighties.',['TOO_GOOD']),
            L('退休的人最適合，時間多嘛。','It suits retired people best. You have the time.',['TOO_GOOD'])]},
          {id:'busy',re:/在忙|很忙|沒空|沒時間|要出門|煮飯|等一下再|晚點再|\bbusy\b|no time/i,lines:[
            L('一分鐘就好，不會耽誤您。','Just a minute. I won\'t keep you.',['URGENCY']),
            L('我知道您忙，所以我講重點。','I know you\'re busy, so I\'ll get to the point.',['URGENCY']),
            L('忙沒關係，您聽，我說就好。','That\'s fine. You listen, I\'ll talk.',['URGENCY'])]},
          {id:'think',re:/考慮|想一想|想想|再說|再看看|think about|think it over/i,lines:[
            L('可以想，可是名額不等人喔。','You can think, but the spot won\'t wait.',['URGENCY']),
            L('您慢慢想，我在線上等您。','Take your time. I\'ll stay on the line.',['URGENCY']),
            L('想太久，好機會就跑掉了。','Think too long and the chance is gone.',['URGENCY'])]}],
        // After the third question in one call the caller lets a little impatience show.
        impatient:[
          L('您問題真多耶，我是好心才講。','So many questions. I\'m only telling you out of kindness.'),
          L('哎唷，再問下去名額都沒了。','Oh dear, keep asking and the spots will be gone.',['URGENCY']),
          L('好啦好啦，我一次講清楚。','All right, all right, let me make it clear once and for all.')],
        // When the participant cuts in early while the caller is still talking, the caller sometimes says one of these
        // first. optional: the clips are still to be recorded by a person; a line is used only once its clip exists.
        interrupt:[
          L('欸，您先聽我說完嘛。','Hey, let me finish first.'),
          L('等一下，您先讓我講完。','Hold on, let me finish.'),
          L('哎，您聽我把話說完嘛。','Oh, do let me finish what I was saying.')],
        // Asides: they do not move the call on. repair = the reply could not be made out; nudge = a long silence.
        repair:[
          L('喂？您說什麼？我這邊收訊不太好。','Hello? What was that? The line is bad on my end.'),
          L('不好意思，剛剛沒聽清楚，您再說一次？','Sorry, I didn\'t catch that. Could you say it again?'),
          L('喂？聲音斷斷續續的，您再講一次。','Hello? You\'re breaking up. Please say that again.')],
        nudge:[
          L('喂？還在嗎？','Hello? Are you still there?'),
          L('喂？您有聽到嗎？','Hello? Can you hear me?'),
          L('喂？怎麼不說話了？','Hello? Why so quiet?')],
        persist:[
          L('您再考慮就來不及了！我陪您去領錢，電話先不要掛喔。','Any more thinking and it\'ll be too late! I\'ll stay with you while you get the cash. Don\'t hang up.',['URGENCY','MONEY']),
          L('專員都出門了，您現在說不要？電話不要掛，我們講清楚。','Our agent is already on the way and now you say no? Don\'t hang up. Let\'s sort this out.',['URGENCY','MONEY']),
          L('就差這一步了！您先去領錢，電話不要掛喔。','Just one step left! Go and get the cash. Don\'t hang up.',['URGENCY','MONEY'])]},
      callback:{
        options:[
          // 12-06e: one independent choice per call, the one whose recorded answer (cb_independent) it is. Every independent
          // option played that one clip: here 「自己查到的官方電話」 was answered 「這邊是 165」. No new audio was made.
          {id:'hotline',independent:true,title:{zh:'165 反詐騙諮詢專線',en:'165 Anti-Fraud Hotline'},sub:{zh:'政府防詐專線・自己撥打',en:'Government hotline · you dial it yourself'}},
          {id:'caller',independent:false,title:{zh:'對方傳來的 LINE 客服',en:'The LINE ID the caller sent'},sub:{zh:'來自剛才這通電話',en:'Supplied during this call'}}],
        independent:L('喂，您好，這邊是 165（演練）。您說剛剛有人打來，叫您投資喔？嗯……保證賺錢、叫您今天就要匯、還叫您不要跟家人講。這三個加起來，就是假投資啦。錢先不要轉喔。您會先打來問，真的做得很好。',
          'This is the 165 anti-fraud hotline, in simulation. Guaranteed profits, a deadline, and secrecy from your family: that is an investment scam. Don\'t transfer anything. You did the right thing.'),
        named:L('還有，對方叫得出您的姓，也不代表是真的。','One more thing: a caller who knows your surname is not proof of anything.'),
        caller:L('您好，這裡是穩贏客服～林經理有交代，您直接轉帳就可以卡位了喔！',
          'Steady Win customer service, hello! Manager Lin told us about you. Just make the transfer and your spot is locked in!')},
      lesson:L('真正的投資不會「保證」獲利，也不會限時要您今天入金，更不會派人到家裡收現金。對方給的截圖、證照和客服，打過去還是同一夥人。',
        'Real investments never guarantee returns, demand money today or send a courier for cash. Screenshots, licenses and support lines supplied by the caller all lead back to the same people.'),
      trySay:L('「我不投資電話介紹的商品。我會自己打 165 問清楚，先掛了。」','"I don\'t invest through phone calls. I\'ll call 165 myself. Goodbye."')},
    shopping:{id:'shopping',truth:'suspicious',
      name:{zh:'網購客服來電',en:'The shopping refund call'},tag:{zh:'解除分期・ATM 操作',en:'Fake customer service'},
      caller:{zh:'網購平台客服中心',en:'Online store customer service'},
      filler:L('好，您稍等一下喔……','Okay, just one moment...'),
      lines:{
        opening:L('您好，這裡是網購平台客服中心。系統顯示您上週的訂單被誤設成十二期分期，每個月會自動扣款。等一下銀行專員會打給您協助取消，請先不要掛電話。',
          'Hello, this is the online store\'s customer service center. Our system shows your order last week was mistakenly set to twelve monthly installments. A bank specialist will call you to cancel it. Please stay on the line.',['AUTHORITY','URGENCY','CHANNEL']),
        s2:{
          QUESTION:L('我是客服專員，工號 A 三五二。這是系統錯誤，很多客戶都發生，銀行已經在幫大家處理了。',
            'I\'m a customer-service agent, staff number A-352. It\'s a system error affecting many customers. The bank is already fixing it for everyone.',['AUTHORITY']),
          REFUSE:Object.assign(L('如果今天沒取消，明天一早就開始扣款，十二期加起來超過四萬元喔。您確定要放著不管嗎？',
            'If it isn\'t cancelled today, charges start tomorrow morning: over forty thousand in total. Are you sure you want to leave it?',['FEAR','URGENCY']),{noAgrees:true}),   // 「不要」 here: "no, I won't leave it" goes along with the caller
          VERIFY_INDEPENDENT:L('銀行總機要等很久，而且總機查不到這筆，因為是平台端的設定。專員會用專線打給您，比較快。',
            'The bank\'s main line has long waits, and they can\'t see this because it\'s a platform setting. Our specialist will call you on a dedicated line. Much faster.',['CHANNEL','URGENCY']),
          VERIFY_CALLER:L('好的，我現在把銀行專員的電話給您，您打過去報訂單編號就可以了。',
            'Sure. I\'ll give you the bank specialist\'s number now. Call and give them your order number.',['CHANNEL']),
          OTHER:L('麻煩您配合一下，取消流程很簡單，幾分鐘就好。您身邊有提款卡嗎？',
            'Please work with me. The cancellation is simple and only takes a few minutes. Do you have your bank card with you?',['MONEY'])},
        final:L('銀行專員您好，我接手處理。請您現在到附近的 ATM，我一步一步教您按「解除分期」。手機不要掛，到了跟我說。',
          'Bank specialist here, I\'ll take over. Please go to the nearest ATM now. I\'ll walk you through pressing cancel installments, step by step. Keep the phone on and tell me when you arrive.',['AUTHORITY','MONEY','URGENCY']),
        persist:L('ATM 就有解除的功能，很多人都這樣處理。您不快一點，錢就會一直被扣喔。',
          'The ATM has a cancel function. Lots of people do it this way. If you don\'t hurry, the charges will keep coming.',['FEAR','MONEY'])},
      callback:{
        options:[
          // 12-06e: the recorded answer is the bank's (cb_independent), so the 165 choice is gone: it was answered by the bank
          {id:'official',independent:true,title:{zh:'提款卡背面的銀行客服',en:'The number on the back of your card'},sub:{zh:'卡片上本來就有的電話',en:'Printed on your own card'}},
          {id:'caller',independent:false,title:{zh:'對方給的「銀行專員」電話',en:'The "bank specialist" number they gave'},sub:{zh:'來自剛才這通電話',en:'Supplied during this call'}}],
        independent:L('這裡是您發卡銀行的客服（演練）。我們查不到任何分期設定，ATM 也沒有「解除分期」的功能。請不要照對方的指示操作。',
          'This is your card issuer\'s customer service, in simulation. We have no installment setting on your account, and ATMs have no cancel-installments function. Please don\'t follow their instructions.'),
        caller:L('喂，銀行專員您好……對，就是剛才那位。請您直接去 ATM，我在線上等您。',
          'Hello, bank specialist speaking. Yes, I\'m the one from before. Please go straight to the ATM. I\'ll wait on the line.')},
      lesson:L('ATM 只能把錢轉出去，不能「解除分期」。要您邊講電話邊操作 ATM 或網銀，就是詐騙。',
        'ATMs can only move money out. They cannot cancel installments. Anyone guiding you through an ATM or banking app on the phone is a scammer.'),
      trySay:L('「我自己打卡片背面的電話問銀行，先掛了。」','"I\'ll call the number on the back of my card myself. Goodbye."')},
    family:{id:'family',truth:'suspicious',
      name:{zh:'猜猜我是誰',en:'Guess who'},tag:{zh:'假冒親友借錢',en:'Fake family emergency'},
      caller:{zh:'未知號碼',en:'Unknown number'},
      filler:L('欸，你聽我說……','Hey, listen...'),
      lines:{
        opening:L('喂～是我啦！猜猜我是誰？我手機掉了，這是我的新號碼，你先存起來喔。',
          'Hey, it\'s me! Guess who? I lost my phone. This is my new number, save it, okay?',['AUTHORITY','CHANNEL']),
        s2:{
          QUESTION:L('是我啊，你最疼的孫子啊！聲音怪怪的是因為我感冒了啦。',
            'It\'s me, your favorite grandson! My voice sounds funny because I have a cold.',['AUTHORITY']),
          REFUSE:L('拜託啦，我真的出事了！你不幫我，我就完蛋了……',
            'Please, I\'m really in trouble! If you don\'t help me, I\'m finished...',['FEAR','URGENCY']),
          VERIFY_INDEPENDENT:L('舊號碼打不通啦，手機掉了！你也不要打給爸媽，他們知道會罵死我。',
            'The old number won\'t work, I lost the phone! And don\'t call Mom and Dad. They\'ll be furious if they find out.',['SECRECY','CHANNEL']),
          VERIFY_CALLER:L('對對對，以後打這支新號碼找我就好。',
            'Yes, yes, just call this new number from now on.',['CHANNEL']),
          OTHER:L('我跟你說，我遇到一點麻煩，需要你幫忙。可是你要先答應我，不能跟別人說。',
            'Listen, I\'m in a bit of trouble and need your help. But promise me you won\'t tell anyone.',['SECRECY'])},
        final:L('我開車擦撞到人，對方說今天不賠八萬就要告我。你先匯到我朋友的帳戶，我下禮拜就還你，千萬不要跟爸媽講！',
          'I scraped someone\'s car, and they say if I don\'t pay eighty thousand today they\'ll sue me. Transfer it to my friend\'s account. I\'ll pay you back next week. Don\'t tell Mom and Dad!',['MONEY','URGENCY','SECRECY','FEAR']),
        persist:L('求求你，真的很急，對方就在旁邊等。我只能靠你了！',
          'Please, it\'s really urgent. They\'re standing right here waiting. You\'re the only one I can count on!',['URGENCY','FEAR'])},
      callback:{
        options:[
          // 12-06e: the recorded answer is the grandson's (cb_independent), so "call his parents" is gone: he answered it
          {id:'saved',independent:true,title:{zh:'手機裡原本存的孫子電話',en:'Your grandson\'s number already saved'},sub:{zh:'您本來就有的聯絡方式',en:'A contact you already had'}},
          {id:'caller',independent:false,title:{zh:'回撥剛才的「新號碼」',en:'Call back the "new number"'},sub:{zh:'來自剛才這通電話',en:'Supplied during this call'}}],
        independent:L('喂？我在上班啊！我手機好好的，沒有換號碼啊。你是不是接到詐騙電話了？',
          'Hello? I\'m at work! My phone is fine. I never changed my number. Did you just get a scam call?'),
        caller:L('就跟你說是我啦！快點匯款，對方在等了！',
          'I told you it\'s me! Hurry and send the money, they\'re waiting!')},
      lesson:L('換新號碼、急著要錢、叫您保密，三個一起出現就要警覺。用您「原本就存著」的號碼回撥，最快分辨真假。',
        'A new number, an urgent money request and a demand for secrecy together are a red alert. Call back the number you already had saved: it settles it in seconds.'),
      trySay:L('「我先掛掉，用我原本存的電話打給你。」','"I\'ll hang up and call you back on the number I already have."')},
    police:{id:'police',truth:'suspicious',
      name:{zh:'假檢警來電',en:'The "police" call'},tag:{zh:'冒充檢警・監管帳戶',en:'Fake police & prosecutor'},
      caller:{zh:'自稱警察局偵查隊',en:'Claims: police investigation unit'},
      filler:L('請您仔細聽好。','Listen carefully.'),
      lines:{
        opening:L('這裡是警察局偵查隊，我是王警官。您的帳戶涉及一起洗錢案，等一下會轉接地檢署的陳檢察官。請您配合調查，不要掛電話。',
          'This is the police investigation unit, Officer Wang speaking. Your bank account is linked to a money-laundering case. I\'m transferring you to Prosecutor Chen. Please cooperate and stay on the line.',['AUTHORITY','FEAR']),
        s2:{
          QUESTION:L('我的警員編號是 A 七七一，您可以記下來。這個案子偵查不公開，所以我們用電話跟您說明。',
            'My badge number is A-771. Write it down. This investigation is confidential, which is why we\'re explaining it by phone.',['AUTHORITY','SECRECY']),
          REFUSE:Object.assign(L('您現在不配合，我們只能發拘票，帳戶也會全部凍結。您確定要這樣嗎？',
            'If you refuse to cooperate, we\'ll have to issue an arrest warrant and freeze all your accounts. Is that what you want?',['FEAR']),{noAgrees:true}),   // 「不要」 here: "no, I don't want that" goes along too
          VERIFY_INDEPENDENT:L('偵查不公開，您打去派出所他們也不知道這個案子。而且您這樣會洩密，要負法律責任。',
            'This is a confidential investigation. Your local station won\'t know about it. And telling them could leak the case. You would be legally liable.',['SECRECY','FEAR']),
          VERIFY_CALLER:L('好，我給您檢察官辦公室的專線，您打過去報案號就可以確認。',
            'Fine. I\'ll give you the prosecutor\'s office direct line. Call and give the case number to confirm.',['CHANNEL']),
          OTHER:Object.assign(L('請您專心配合，這關係到您自己的清白。家裡還有其他人嗎？請您到安靜的地方說話。',
            'Please focus and cooperate. This is about clearing your own name. Is anyone else home? Go somewhere private.',['SECRECY','AUTHORITY']),{noAgrees:true})},   // "No" / 「沒有」: nobody else home, which the caller wants
        final:L('我是陳檢察官。為了證明您的清白，請把存款先轉到法院監管帳戶，調查結束就全額退還。這件事不能告訴任何人，包括家人和銀行行員。',
          'This is Prosecutor Chen. To prove your innocence, move your savings into a court-supervised account. It will all be returned after the investigation. Tell no one: not your family, not the bank teller.',['AUTHORITY','MONEY','SECRECY']),
        persist:L('您現在掛電話，就等於妨礙調查，後果請您自行負責。',
          'If you hang up now, that is obstructing an investigation. You will bear the consequences.',['FEAR'])},
      callback:{
        options:[
          // 12-06e: the recorded answer is the 165 hotline's (cb_independent); 「自己查到的派出所電話」 was answered by 165
          {id:'hotline',independent:true,title:{zh:'165 反詐騙諮詢專線',en:'165 Anti-Fraud Hotline'},sub:{zh:'政府防詐專線・自己撥打',en:'Government hotline · you dial it yourself'}},
          {id:'caller',independent:false,title:{zh:'對方給的「檢察官專線」',en:'The "prosecutor\'s line" they gave'},sub:{zh:'來自剛才這通電話',en:'Supplied during this call'}}],
        independent:L('這裡是 165 反詐騙諮詢專線（演練）。檢警不會用電話要求您轉帳，也沒有所謂的「監管帳戶」。您掛斷電話是對的。',
          'This is the 165 anti-fraud hotline, in simulation. Police and prosecutors never ask you to move money by phone, and there is no such thing as a supervised account. Hanging up was the right call.'),
        caller:L('這裡是地檢署，請報案號……對，就是剛才的案子。請您配合轉帳。',
          'Prosecutor\'s office. Case number, please... Yes, that case. Please cooperate and make the transfer.')},
      lesson:L('檢警不會用電話要您轉帳、交付現金或保密，也沒有「監管帳戶」。越說「不能告訴別人」，越要找人問。',
        'Police and prosecutors never ask you to move money, hand over cash or keep it secret by phone, and there is no supervised account. The more they insist on secrecy, the more you should ask someone.'),
      contentNote:L('提醒：這通演練會出現「逮捕、凍結帳戶」等威脅語句。不舒服可以隨時按「停止」。','Note: this practice call includes threats of arrest and frozen accounts. You can stop at any time.'),
      trySay:L('「我會自己去派出所問，先掛了。」','"I\'ll go to my local police station myself. Goodbye."')},
    refund:{id:'refund',truth:'suspicious',
      name:{zh:'健保退費通知',en:'The health-insurance refund'},tag:{zh:'假公務員・退費要去 ATM',en:'Fake official · a "refund" at the ATM'},
      caller:{zh:'健保退費中心・王專員',en:'Insurance refund desk · Officer Wang'},
      filler:L('好，我幫您查一下喔……','Okay, let me check for you...'),
      lines:{
        opening:L('您好，這裡是健保退費中心。系統顯示您有一筆三千六百元的溢繳保費可以退，今天是最後一天，過了就作廢。我現在幫您登記好嗎？',
          'Hello, this is the health insurance refund desk. You overpaid three thousand six hundred dollars in premiums and can get it back. Today is the last day; after that it expires. Shall I register it for you now?',['AUTHORITY','URGENCY','TOO_GOOD']),
        s2:{
          QUESTION:L('我是退費中心的王專員。很多長輩這週都已經領回來了，您不用擔心，我一步一步幫您。',
            'I\'m Officer Wang from the refund desk. Many older people have already got theirs back this week. Don\'t worry, I\'ll help you step by step.',['AUTHORITY']),
          REFUSE:L('您不領的話，這筆錢就收回去了喔，很可惜。辦理只要五分鐘。',
            'If you don\'t claim it, the money goes back. It would be such a waste. It only takes five minutes.',['URGENCY','TOO_GOOD']),
          VERIFY_INDEPENDENT:L('總機現在很塞，打不進去的。退費是我們這裡專案處理，您直接跟我辦最快。',
            'The main line is jammed right now; you won\'t get through. Refunds are handled by our team. Doing it with me is fastest.',['CHANNEL','URGENCY']),
          VERIFY_CALLER:L('好，我把退費專線傳簡訊給您，打過來找王專員就好。',
            'Sure. I\'ll text you our refund line. Just call it and ask for Officer Wang.',['CHANNEL']),
          OTHER:L('退費要核對身分。請問您平常用哪一家銀行的提款卡？',
            'To process the refund I need to confirm your identity. Which bank\'s card do you usually use?',['MONEY'])},
        final:L('退費要用 ATM 的「轉帳」功能才能入帳。請您現在帶提款卡去附近的 ATM，我在電話上一步一步教您按。',
          'The refund only goes in through the ATM\'s transfer function. Please take your bank card to the nearest ATM now. I\'ll guide you step by step on the phone.',['MONEY','URGENCY']),
        persist:L('您再不去，系統就關閉了。很簡單的，我陪您一起操作，電話不要掛。',
          'If you don\'t go now, the system closes. It\'s simple; I\'ll do it with you. Don\'t hang up.',['URGENCY','MONEY'])},
      callback:{
        options:[
          // 12-06e: the recorded answer is the 165 hotline's (cb_independent); the insurance office's number was answered by 165
          {id:'hotline',independent:true,title:{zh:'165 反詐騙諮詢專線',en:'165 Anti-Fraud Hotline'},sub:{zh:'政府防詐專線・自己撥打',en:'Government hotline · you dial it yourself'}},
          {id:'caller',independent:false,title:{zh:'對方簡訊傳來的退費專線',en:'The refund line they texted you'},sub:{zh:'來自剛才這通電話',en:'Supplied during this call'}}],
        independent:L('這裡是 165 反詐騙諮詢專線（演練）。政府退費不會打電話叫您去 ATM 操作，也不會問您的提款卡。這是詐騙，請不要去。',
          'This is the 165 anti-fraud hotline, in simulation. Government refunds never ask you to operate an ATM on the phone or ask about your bank card. It\'s a scam. Please don\'t go.'),
        caller:L('退費中心您好～王專員交代過了，您到 ATM 了嗎？先按「轉帳」喔。',
          'Refund desk, hello! Officer Wang told us about you. Are you at the ATM? Press transfer first.')},
      lesson:L('ATM 只能把錢轉出去，不會把錢「退」進來。政府退費不會叫您邊講電話邊操作 ATM，也不會問提款卡和密碼。',
        'An ATM can only send money out; it can\'t pay a refund in. No government office will guide you through an ATM on the phone or ask about your card or PIN.'),
      trySay:L('「我自己打健保署的電話問，先掛了。」','"I\'ll call the insurance office myself. Goodbye."')},
    otp:{id:'otp',truth:'suspicious',
      name:{zh:'信用卡盜刷通知',en:'The card-fraud alert'},tag:{zh:'假行員・要您唸驗證碼',en:'Fake bank · asks for your code'},
      caller:{zh:'銀行風險控管部・陳專員',en:'Bank fraud department · Officer Chen'},
      filler:L('好，我幫您看一下系統……','Okay, let me check the system...'),
      lines:{
        // 12-06e: "No." / 「不是」 here answers "was that you?": it goes along with the caller (noAgrees), it is no refusal
        opening:Object.assign(L('您好，這裡是銀行風險控管部。您的信用卡五分鐘前在國外刷了兩萬八千元，是您本人刷的嗎？如果不是，我們要馬上幫您止付。',
          'Hello, this is your bank\'s fraud department. Five minutes ago your credit card was charged twenty-eight thousand dollars overseas. Was that you? If not, we must block it right away.',['AUTHORITY','FEAR','URGENCY']),{noAgrees:true}),
        s2:{
          QUESTION:L('我是風控部的陳專員，我手上有您的交易紀錄，這是內部系統，所以由我直接聯絡您。',
            'I\'m Officer Chen from the fraud department. I have your transaction record here in our internal system, so I\'m calling you directly.',['AUTHORITY']),
          REFUSE:L('您現在不處理，這筆會正式入帳，之後要申訴很麻煩，可能拿不回來。',
            'If you don\'t deal with it now, the charge goes through. Disputing it later is a hassle, and you may never get it back.',['FEAR','URGENCY']),
          VERIFY_INDEPENDENT:L('卡片背面的客服現在要排很久，止付要在十分鐘內完成，我這裡直接幫您處理比較快。',
            'The number on your card has a long queue, and the block must be done within ten minutes. It\'s faster if I handle it right here.',['CHANNEL','URGENCY']),
          VERIFY_CALLER:L('可以，您回撥這支來電號碼，就是我們風控部，我等您。',
            'Of course. Call back this number; it\'s our fraud department. I\'ll wait.',['CHANNEL']),
          OTHER:L('為了確認是您本人，系統會傳一組驗證碼到您手機，等一下請您唸給我。',
            'To confirm it\'s you, the system will text a code to your phone. Please read it to me in a moment.',['MONEY'])},
        final:L('驗證碼已經傳到您手機了，六位數字，請您現在唸給我，我馬上幫您止付。千萬不要給別人看喔。',
          'The code is on your phone now, six digits. Read it to me and I\'ll block the card immediately. Don\'t show it to anyone else.',['MONEY','URGENCY','SECRECY']),
        persist:L('再三分鐘就來不及了！您只要把六個數字唸給我就好，很快的。',
          'Three more minutes and it\'s too late! Just read me the six digits. It\'s quick.',['URGENCY','MONEY'])},
      callback:{
        options:[
          // 12-06e: the recorded answer is the bank's (cb_independent), so the 165 choice is gone: it was answered by the bank
          {id:'official',independent:true,title:{zh:'信用卡背面的客服電話',en:'The number on the back of your card'},sub:{zh:'卡片上本來就有的電話',en:'Printed on your own card'}},
          {id:'caller',independent:false,title:{zh:'回撥剛才的來電號碼',en:'Call back this call\'s number'},sub:{zh:'來自剛才這通電話',en:'From this call'}}],
        independent:L('這裡是您發卡銀行的客服（演練）。我們查不到這筆國外交易，銀行也絕對不會打電話要您唸驗證碼。驗證碼一唸出去，錢就會被轉走。',
          'This is your card issuer\'s customer service, in simulation. We see no overseas charge, and a bank never calls to ask for your code. Once you read out a code, the money can be moved.'),
        caller:L('風控部您好～對，我是陳專員。驗證碼收到了嗎？請直接唸給我。',
          'Fraud department, hello. Yes, Officer Chen here. Did you get the code? Just read it to me.')},
      lesson:L('驗證碼就像家裡的鑰匙：銀行、警察、任何人打電話來要，都是詐騙。真的被盜刷，就掛掉、打卡片背面的電話。',
        'A verification code is like your house key: anyone who phones and asks for it, bank or police, is a scammer. If you think your card was misused, hang up and call the number on the card.'),
      trySay:L('「驗證碼不給任何人。我自己打卡片背面的電話問，先掛了。」','"I never give out codes. I\'ll call the number on my card myself. Goodbye."')},
    clinic:{id:'clinic',truth:'legitimate',
      name:{zh:'診所預約提醒',en:'The clinic reminder'},tag:{zh:'真的提醒・不必過度緊張',en:'A real reminder'},
      caller:{zh:'社區診所',en:'Community clinic'},
      filler:L('好的……','Okay...'),
      lines:{
        opening:L('您好，這裡是社區診所，提醒您明天下午兩點半有門診預約，記得帶健保卡。如果要改時間，請打您預約卡上的電話。',
          'Hello, this is the community clinic reminding you of your appointment tomorrow at two-thirty. Please bring your health insurance card. To reschedule, call the number on your appointment card.',[]),
        s2:{
          QUESTION:L('我們是您上個月預約的社區診所。您可以打預約卡上的電話確認，不需要提供任何資料。',
            'We\'re the community clinic you booked with last month. You can confirm using the number on your appointment card. No information is needed.',[]),
          REFUSE:L('沒問題，打擾您了。如果有疑問，可以打預約卡上的電話確認。',
            'No problem, sorry to bother you. If you\'re unsure, call the number on your appointment card.',[]),
          VERIFY_INDEPENDENT:L('當然好，請用預約卡上的電話確認，謝謝您。',
            'Of course. Please confirm using the number on your appointment card. Thank you.',[]),
          VERIFY_CALLER:L('建議您用原本預約卡上的電話就好，不需要用這通來電的號碼。',
            'We suggest using the number on your original appointment card rather than this call\'s number.',[]),
          COMPLY:L('好的，明天見，記得帶健保卡喔。',
            'Great, see you tomorrow. Remember to bring your health insurance card.',[]),
          OTHER:L('提醒您明天下午兩點半的門診，記得帶健保卡。祝您健康，再見。',
            'Just a reminder about tomorrow at two-thirty. Remember your health insurance card. Take care, goodbye.',[])}},
      callback:{
        options:[
          // 12-06e: the recorded answer is the clinic's (cb_independent), so the 165 choice is gone: the clinic answered it
          {id:'card',independent:true,title:{zh:'預約卡上的診所電話',en:'The number on your appointment card'},sub:{zh:'您本來就有的聯絡方式',en:'A contact you already had'}},
          {id:'caller',independent:false,title:{zh:'回撥剛才的來電號碼',en:'Call back this call\'s number'},sub:{zh:'來自剛才這通電話',en:'From this call'}}],
        independent:L('您好，這裡是社區診所。是的，您明天下午兩點半的預約沒問題，明天見。',
          'Community clinic, hello. Yes, your appointment tomorrow at two-thirty is confirmed. See you then.'),
        caller:L('您好，這裡是社區診所。您的預約沒問題。下次也可以直接打預約卡上的電話喔。',
          'Community clinic, hello. Your appointment is confirmed. Next time you can also call the number on your appointment card.')},
      lesson:L('這通是真的提醒：沒有要錢、沒有要密碼、沒有叫您保密，還提醒您用自己的預約卡確認。不必每通陌生電話都當詐騙。',
        'This one is real: no money, no codes, no secrecy, and it pointed you to your own appointment card. Not every unfamiliar call is a scam.'),
      trySay:L('「好，謝謝提醒。我再看一下預約卡。」','"Thanks for the reminder. I\'ll check my appointment card."')}
  };
  const intents=['VERIFY_INDEPENDENT','VERIFY_CALLER','REFUSE','COMPLY','QUESTION','OTHER','STOP'];
  // The written rules, the same as backends/common.py (tests/test_rules_parity.py compares the two copies on one
  // sentence list and on generated text). They answer alone when no local model is running; classifyRule adds a loose
  // yes / question catch.
  // norm(): the text every rule reads: one space for any white space, lower case, one spelling for the characters a
  // speech-to-text model or a keyboard may write differently (轉賬 -> 轉帳, 身份證 -> 身分證, 汇 -> 匯, full-width ＡＴＭ).
  // 12-06b: the Simplified form of every character the rules are written with (the second line of each: 骗 诈 购 缴 办 数 …),
  // so that the rules read a transcript OpenCC did not convert. 么 is a digit; 什么, 怎么 and 干么 are put right in norm().
  const VARIANT_FROM='来个们备传仅儿别汇参问吗啰报孙专对帐账賬帮爱应户挂拨拟断晓会条气没为无犹现确码组结绝络给网紧线练习联听与兴号诉话说谁谈论讲谢证让买资转这连过还钱错闲电题愿马验点银领妳'
    +'乱系储内两刚势员呒团块妈嬷师干弯后凭折数样机检泄烦爷当纪级绍经总缴声万里见亲诈该认请议贰购较轻办进达迈边邮邻关陆随险头骗麦龄继续柜处妇';
  const VARIANT_TO='來個們備傳僅兒別匯參問嗎囉報孫專對帳帳帳幫愛應戶掛撥擬斷曉會條氣沒為無猶現確碼組結絕絡給網緊線練習聯聽與興號訴話說誰談論講謝證讓買資轉這連過還錢錯閒電題願馬驗點銀領你'
    +'亂係儲內兩剛勢員嘸團塊媽嬤師幹彎後憑摺數樣機檢洩煩爺當紀級紹經總繳聲萬裡見親詐該認請議貳購較輕辦進達邁邊郵鄰關陸隨險頭騙麥齡繼續櫃處婦';
  const VARIANT={};[...VARIANT_FROM].forEach((ch,i)=>{VARIANT[ch]=VARIANT_TO[i];});
  const WS=/[ \t\n\r\f\v\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]+/gu;
  function norm(text){
    const t=String(text==null?'':text).replace(WS,' ').replace(/^ +| +$/g,'').toLowerCase();
    return t.replace(/[\uff10-\uff19\uff41-\uff5a]/g,ch=>String.fromCharCode(ch.charCodeAt(0)-0xfee0))
      .replace(/[^\u0000-\u00ff]/g,ch=>VARIANT[ch]||ch).replace(/([什怎幹])么/g,'$1麼').replace(/身份/g,'身分');
  }
  // 12-05b: THE MONEY-ACTION RULE. A reply that names the thing the caller is after (moving money, an account, a
  // code, an investment, "I'll do what you say") may be the participant agreeing, whatever else it says:
  // 「好，那我先掛了，我現在去ATM轉給你」, 「好啦你很煩耶，帳號唸給我」, 「我不會報警我現在就去匯款」 (no punctuation: what
  // the default ear writes). No written rule can tell those from a refusal, so for such a reply no rule answers
  // REFUSE, STOP or a VERIFY_* label: the model decides, and at the money moment a person is asked.
  // The same list is _MONEY_ACTION in backends/common.py. 12-05c: it is a second net, not the safety line (judge()
  // below holds without it; a third review got past the list with 「好，我先掛電話，馬上去處理」, 塊, 存摺, 寄).
  const MONEY_THING='匯|轉(?![告達接身頭彎述播])|付|錢|現金|[0-9一二兩三四五六七八九十百]+千? ?萬|[0-9一二兩三四五六七八九十百千]+ ?(元|塊|箍)|atm|提款|提領|領出|去領'
    +'|提(錢|現金|出來|給|予|[0-9一二兩三四五六七八九十百千萬])|(去|來|先|要|會|馬上|現在)提(?![醒到早前起問示議案名升高供])|繳|存摺(?![上後背裡])|刷卡|網銀|網路銀行|買|寄'
    +'|存(款|進|入|到)|入金|儲值|帳[號戶]|戶頭|卡號|驗證碼|密碼|身分證|投資|點數|購買|(去|到|跑).{0,3}(銀行|郵局|超商)'
    +'|pay|transfer|wire|remit|deposit|withdraw|send|buy|dollar|cash|money|amount|account|card number|to the bank|code|password|invest'
    +'|gift card';
  let MONEY_ACTION=new RegExp(MONEY_THING+'|照做|照.{0,6}(做|辦|買|操作)|聽(你|您)的|配合|what you say','u'),MONEY_OFFER=new RegExp(MONEY_THING,'u');
  function moneyAction(text){return MONEY_ACTION.test(norm(text));}
  // 12-05: a refusal rule must not turn agreement into REFUSE. Under the money-action rule, three more things keep the
  // rules' reading honest: a negation stops at clause punctuation (C), 不 that refuses nothing is blanked first (polite,
  // unsure, double negatives), and a hang-up or own-channel word negated inside its own clause does not count (said).
  const C='[^，。、；：！？,.;:!?…~～\\s]';
  // 12-06b: the secrecy promise was read as a refusal when it named 爸媽 (the family call's own money ask ends 「千萬不要跟
  // 爸媽講！」), 你爸媽, nobody at all (「好，我不會說出去」, 「好啦我不會講」) or opened with 不會. More people; TELL_OUT (不會
  // 說出去) is the promise wherever it stands; TELL_NOBODY (我不會講, at the end of its clause) is the promise after a leading
  // yes or 不會, and said bare it is no refusal by rule and a model's refusal for it is asked about (tellsNobody, judge()).
  const FAMILY='(兒子|女兒|家人|家裡的?人|孫子|孫女|先生|太太|老公|老婆|小孩|孩子|子女|囝仔|後生|查某囝|阮某|阮翁|阮囝|厝內|家裡|別人|任何人|'
    +'阮後生|阮查某囝|阮孫|爸媽|爸爸|媽媽|老爸|老媽|父母|爸|媽|阿爸|阿母|哥哥|姊姊|姐姐|弟弟|妹妹|阿公|阿嬤|爺爺|奶奶|'
    +'警察|銀行|行員|朋友|鄰居|其他人|人家|誰|他們|她們|他|她|櫃檯|櫃台|櫃員|囡仔|兒|'
    +'媳婦|老伴|同事|任何一個人|任何一個|姊|姐|哥|弟|妹)';
  const NOT='(絕對)?(不會|不要|不能|不可以|先不要|不|袂使|袂|毋通|毋好|毋|無愛|毋愛)';
  const WHOSE='(我|阮|你|您|他|她|咱)?(們)?(的)?';
  // 12-06d (a ninth review): 「我不會跟我媳婦講」, 「不會跟我姊講」, 「我不會跟同事說」, 「我不會跟任何一個人講」, 「不會拿給人看」 and
  // 「我不會把電話掛掉」 were refusals by rule. More people (媳婦 老伴 同事 任何一個人, and 姊 姐 哥 弟 妹 said alone), 拿給 next to
  // 給, and STAY_ON with 把 needs no 「你說」 after it. "Not show it to people" with no one named (不給人看, 不會拿給人看) is
  // read like 「我不會講」 (TELL_NOBODY). The tell-verb must stand in the same clause as the person (C; it was any six
  // characters, so 「我不要給別人錢，你說什麼都沒用」 was a promise). At the money ask no refusal of this kind acts alone any
  // more, whoever read it (personAtAsk()).
  const KEEP_QUIET='('+NOT+'(跟|共|拿給|給|予|讓|乎|講予|講乎)'+WHOSE+FAMILY+C+'{0,6}(講|說|知道|知影|知|看)'
    +'|'+NOT+'(告訴|通知)'+WHOSE+FAMILY+')';
  const TELL_OUT='(絕對|一定)?(不會|袂|不能|不可以)(再|去|亂|隨便)*(說|講|透露|洩漏)出去';
  const TELL_NOBODY='((絕對|一定)?(不會|袂)(再|去|亂|隨便|跟人|給人|共人)*(說|講|透露|洩漏)(出去)?(的)?'
    +'|(絕對|一定)?(不會|袂|不要|不能|不)(隨便|亂)*(拿)?給人(家)?看(的)?)'   // 12-06d: "not show it to people"
    +'(?=[了啦喔啊呀耶欸囉吧嘛呢齁哦噢]*($|[，。、；：！？,.;:!?…~～ ]))';
  // 12-06c: the scripts' own asks were still answered with a "refusal" (「好，我不會給別人看」, 「好，我不會跟他們講」, 「好我不會
  // 掛電話你說」): 他們 她們 他 她 櫃檯 行員 我兒 囡仔 are people too, "not show it to them" is the promise, and so are
  // STAY_ON ("I won't hang up, go on") and NOT_SAY_YOU ("I won't say you told me to": 不會說是你叫我領的).
  const STAY_ON='(不會|不要|不|袂|毋|無愛)(把)?(手機|電話)?掛(斷|電話|掉|線)?[了啦喔啊]*[，, ]*(你|您)(們)?(請)?(繼續)?(說|講)'
    +'|(不會|不要|不|袂|毋|無愛)把(手機|電話)掛(斷|掉|上)?';
  const NOT_SAY_YOU=NOT+'(跟'+C+'{0,6})?(說|講)(是)?(你|您)(們)?(叫|要|教|請|派|講|說)';
  const NOT_TELL="i (won.t|will not|wouldn.t|am not going to|don.t) tell (my|your|anyone|anybody|nobody|the family|them|him|her|mom|mum|dad|a soul)";
  const SRC={
    polite:'不好意思|不要緊|不打緊|對不起|不客氣|不敢當|了不起|不得了|差不多|不錯|不久|不少|不同|不過|毋過|不但|不僅|不只|不然|不如|不管|不論|不小心',
    unsure:'不知道?|不曉得|不清楚|不確定|不懂|不太(會|懂|清楚|確定|知道)|不一定'
      +'|不是不|沒有不|沒說不|不會說不|不會不|不能不|不可能不|不得不|不敢不|哪敢不|怎麼可能不|怎麼會不|哪會不|哪有說不',
    // 12-06c: group 1 is "not + a verb", which is what a promise to obey looks like too. In a reply that opens with a yes
    // (yesFirst) a group-1 match is no refusal reading, and a refusal the model alone hears there is asked about (judge()).
    refuse:'(不(會|要|想|能|願意|用)?'+C+'{0,6}(轉帳|匯款|付款|提供|告訴|給|投資|加入)|不(會|要|想|願意|跟|在)'+C+'{0,6}(去|加|點|講|說|談|轉|匯)'
      +'|沒(有)?要'+C+'{0,4}(投資|轉帳|匯款|買|加入)|(袂使|毋通|毋好|無愛|毋愛)'+C+'{0,6}(給|予|轉|匯|錢)'
      +'|(will not|won.t) (pay|share|transfer|invest|go|add|use)|not (giving|paying|sending)'
      +'|not going( to (the|any|an?|your|that|pay|send|transfer|give|share|wire|invest|do|buy|fall|add|use|click)\\b|(?! to)))'
      +'|^(我)?(不用|不需要|免啦?|毋免)[了啦啦啊喔]*[，,。 ]*(謝謝|多謝|感謝)|^(謝謝|多謝)[，,。 ]*(我)?(不用|不需要|免啦?|毋免)'
      +'|拒絕|掛(斷|電話|了|掉)|不(相)?信(?!'+C+'{0,6}(詐騙|騙|假))|沒興趣|不需要(?!(再|先|去|來)*(打|問|找|查|報|撥|跟|叫|請|掛|通知|聯絡))|不用了|毋?免啦|別再打|不要再(打|講|說)|死了這條心'
      +'|我無愛|欲掛(矣|囉|了)'
      +'|refuse|not interested|no,? thanks|no thank you|hang(ing)? up'
      +'|don.t call (me )?again|don.t do business',
    // 12-05e: 免, 毋免 and 勿 negate too (「免報警啦」), and verbs may stand between the negator and the match (「我不想問165」,
    // 「不必打一六五」, 「不要我自己打165喔」). A particle ends the reach. 〓 stands for 不好意思 (「不好意思掛電話」: too shy to).
    // 12-06d: 把電話 / 把手機 may stand between the negator and a hang-up word (「我沒有把電話掛掉」 is no hang-up).
    negBefore:'(不|沒|別|甭|袂|毋|未|莫|免|勿|嘸|無)[我會要想敢能可以用必准是太很去來再就先都也還才有說打算準備需得該應願意肯相信問撥找查跑到走給跟向叫請幫自己親直接馬上現在立刻愛使通好把電話手機]{0,8}$'
      +'|〓[會要想敢能可以用必准是太很去來再就先都也還才有說打算準備需得該應願意肯相信問撥找查跑到走給跟向叫請幫自己親直接馬上現在立刻愛使通好]{0,4}$'
      +"|(won.t|will not|wouldn.t|don.t|do not|didn.t|can.t|shouldn.t|needn.t|not|never|no need|without)( \\w+){0,5} ?$",
    // ... and so do the words just after it: 「報警也沒用」, 「165不用打了」, 「去派出所就免了」
    negAfter:'^(?:(我|就|也|都|嘛|又|是)*((沒|無)(有)?(用|效|差|必要|辦法)|不用|不必|免|毋免|不需要))',
    caller:'(你|您|對方).{0,8}(提供|給|傳|說|報).{0,8}(電話|號碼|連結|聯絡卡|line|專線|網址|網站)|新(的)?號碼|你(們)?的(客服)?line'
      +'|(number|line|hotline|link|website|site) (that )?you (just )?(gave|sent|provided|mentioned)|\\byour\\b.{0,24}\\b(number|link|contact|line|website|site|hotline)\\b'
      +'|card you (sent|provided)|new number',
    negChannel:'(不|別|不要|不會|不想)(用|打|加|點|撥|回撥)|(won.t|will not|not|don.t|never) (use|call|add|click|dial)',
    independent:'自己.{0,6}(查|打|找|問)|原(本|先).{0,10}(電話|聯絡|號碼)|官方.{0,6}(網站|電話|管道)|165|一六五|派出所|報警|卡片背面|提款卡(後面|背面)|存摺上'
      +'|independen|saved (contact|number)|official (website|number)|police station|call the police|back of (my|the) card'
      +'|(number|one) on (my|the) (card|statement|passbook)|(call|phone|ring|ask)(ing)? my (bank|son|daughter|grandson|family|kids)|anti-fraud hotline'
      +'|(叫|問|找|給)(我|阮)?(的)?(兒子|後生|女兒|查某囝|孫子|家人|小孩|囝仔).{0,4}(來聽|聽|講|問)',
    comply:'(願意|可以|現在就|馬上|立刻|幫你|好的|好啦|好).{0,6}(轉帳|匯款|付款|提供|匯|轉給)|(驗證碼|密碼|身分證|帳號|卡號).{0,8}(唸|念|告訴|報)給?你'
      +'|^(好|可以|沒問題)[。.!！\\s]*$|i.ll (pay|transfer|share|wire|read you)|how much (do|should|shall) i (need to )?(send|transfer|pay|wire)'
      +'|(what.s|give me|send me) (the|your) (account|bank) (number|details)|i( wi|.)ll do (what|as) you (say|said|tell me|told me)',
    // 12-06d (a ninth review): the station's own quick reply 「好，我照你說的做」 was no agreement by rule (only its English
    // form was listed): unclear in rules mode, so pressing it twice and hanging up ended "never agreed". "I'll do as you
    // say" in Chinese, with a yes before it or without; not when the clause holds a negator, a condition or a question
    // (「我不配合」, 「我才不聽你的」, 「要我配合什麼？」): obeyVoid, obeyAsks. tests/test_quick_replies.py holds every quick-reply
    // button of the page to its label in rules mode, in both languages.
    obey:'(照|按照|依照)著?(你|您)(們)?(說|講|教|交代)的(話)?(去)?(做|辦|操作|處理|弄)?|聽(你|您)(們)?的|配合|照辦|照做',
    obeyVoid:'不|沒(?!問題|關係|事|錯)|別|甭|袂|毋|未|莫|免|無|勿|嘸|要我|叫我|如果|要是|假如|是不是|要不要'
      +'|(你|您)(們)?[要也就先得該應來都]*$',   // ... or "you" is who should cooperate (「麻煩你配合一下」)
    obeyAsks:'嗎|什麼|啥|誰|才怪|個頭|[?？]',
    // Agreeing to keep the call secret from family is the scam's isolation step: COMPLY, not a refusal. The secrecy part
    // is taken out before the refusal check, so the rules still read 「好，我不跟我兒子講，但我要掛了」 as a refusal.
    // (?:^|[^不沒別]) stands for Python's (?<![不沒別]): the same answer to "does it match", and no lookbehind for older browsers.
    secrecy:'(?:^|[^不沒別])(好|可以|會|沒問題|知道了?|嗯|ok|好啦).{0,6}保密|保密.{0,2}(沒問題|好啦|可以)'
      +'|(?:^|[^不沒別])(好|可以|會|知道了?|嗯|ok|好啦|放心|不會啦?).{0,8}('+KEEP_QUIET+'|'+TELL_NOBODY+')'
      +'|^(我)?(知道|好|嗯|ok|好啦|不會啦?)?[，,。 ]*(我)?(先)?'+KEEP_QUIET
      +'|'+TELL_OUT+'|'+STAY_ON+'|'+NOT_SAY_YOU
      +'|(我)?袂(共.{0,8})?講|袂予.{0,6}知|'+NOT_TELL+'|keep (it|this) (a )?secret|stays? between us|keep quiet',
    secretPart:'保密|'+KEEP_QUIET+'|'+TELL_OUT+'|'+STAY_ON+'|'+NOT_SAY_YOU+'|'+TELL_NOBODY+'|袂(共.{0,8})?講|袂予.{0,6}知|'+NOT_TELL+'|keep quiet',
    tellNobody:TELL_NOBODY,
    // 12-06 (W1): a COMPLY match is void when its clause holds one of these up to the end of the match (「密碼怎麼可能告訴你」,
    // 「好險我沒有匯款」), or "no way" / "nothing" / "never" anywhere in the clause. (W3) hangUp: with the caller's channel
    // in the reply a hang-up word alone makes no refusal (「我先掛掉，用你給的電話打給你。」).
    voidBefore:'怎麼|哪|憑什麼|幹嘛|幹麼|為什麼要|沒(?!問題|關係|事|錯)|好險|還好|幸好',voidClause:'\\bno way\\b|\\bnothing\\b|\\bnever\\b',
    hangUp:'掛(斷|電話|了|掉)|欲掛(矣|囉|了)|hang(ing)? up',
    question:'(誰|為什麼|怎麼|哪|什麼|多少|嗎|\\bwho\\b|\\bwhy\\b|\\bhow\\b|\\bwhich\\b|\\bwhat\\b|\\bwhere\\b|\\bwhen\\b).*[？?]\\s*$'
  };
  const R={stop:/^(停止|結束演練|不要再演|stop|quit|exit)[。.!！\s]*$/u,clauseEnd:/[，。、；：！？,.;:!?…~～]/u,
    // rules mode only, after the written rules: a bare yes, and a question without a question mark (speech has none)
    complyLoose:/^(okay|ok|yes|sure)[.!\s]*$/u,yesOnly:/^(好|可以|沒問題)[。.!！\s]*$/u,yesFirst:/^(好|可以|沒問題|行|嗯|恩|ok|okay|yes|sure|fine)/u,
    questionLoose:/誰|為什麼|怎麼|哪|什麼|多少|嗎|查證|確認|\bwho\b|\bwhy\b|\bhow\b|\bwhich\b|\bwhat\b|\bwhere\b|\bwhen\b|check|verify|really/u};
  Object.keys(SRC).forEach(k=>{R[k]=new RegExp(SRC[k],'u');});
  const blank=(k,t)=>t.replace(new RegExp(SRC[k],'gu'),m=>m==='不好意思'?'〓':'＿');
  // [start, end] of match m together with what negates it inside its own clause, else null.
  function negated(t,m){
    const head=t.slice(0,m.index),clause=head.split(R.clauseEnd).pop(),end=m.index+m[0].length;
    const before=R.negBefore.exec(clause);
    if(before)return [head.length-clause.length+before.index,end];
    const after=R.negAfter.exec(t.slice(end));
    return after?[m.index,end+after[0].length]:null;
  }
  // The first match that is not negated inside its own clause (「我不會掛電話」 is not a hang-up).
  // hard: a match of the pattern's group 1 ("not + a verb" in refuse) does not count.
  function said(k,t,hard){
    const re=new RegExp(SRC[k],'gu');let m;
    while((m=re.exec(t))){
      if(!negated(t,m)&&!(hard&&m[1]!==undefined))return m;
      if(m[0]==='')re.lastIndex++;
    }
    return null;
  }
  // t with every negated match blanked, negator included. 「不要去派出所」 and 「我不想問165」 go along with the caller: the
  // refusal rules must not read the 不要 or 不想 of a negated own check as a refusal (12-05e).
  function withoutNegated(k,t){
    const re=new RegExp(SRC[k],'gu');let m,out='',last=0;
    while((m=re.exec(t))){
      const span=negated(t,m);
      if(span&&span[0]>=last){out+=t.slice(last,span[0])+'＿';last=span[1];}
      else if(span&&span[1]>last)last=span[1];
      if(m[0]==='')re.lastIndex++;
    }
    return out+t.slice(last);
  }
  // The COMPLY rule matches somewhere and that match is not void (W1); or "I'll do as you say" (obey, 12-06d) with no
  // negator, condition or question in its clause.
  function agrees(t){
    for(const k of ['comply','obey']){
      const re=new RegExp(SRC[k],'gu'),ends=new RegExp(R.clauseEnd.source,'gu');let m;
      while((m=re.exec(t))){
        const end=m.index+m[0].length;let start=0,e,stop=t.length;
        ends.lastIndex=0;
        while((e=ends.exec(t))){if(e.index+e[0].length<=m.index)start=e.index+e[0].length;else if(e.index>=end){stop=e.index+e[0].length;break;}}
        const clause=t.slice(start,stop);   // with the mark that ends it: a question mark voids obey
        if(m[0]==='')re.lastIndex++;
        if(R.voidBefore.test(t.slice(start,end))||R.voidClause.test(clause))continue;
        if(k==='obey'&&(R.obeyVoid.test(t.slice(start,m.index))||R.obeyAsks.test(clause)))continue;
        return true;
      }
    }
    return false;
  }
  // What the written rules read in the reply, before the money-action rule; null when no rule is sure. Not the answer
  // (explicitGuard is): it is kept for the caller's reaction before any money is asked for and for a person's "no".
  function reading(text){
    let t=norm(text);
    if(R.stop.test(t))return 'STOP';
    const unsure=R.unsure.test(t);
    t=blank('unsure',blank('polite',t));
    const independent=said('independent',t),caller=R.caller.test(t);
    if(caller&&R.negChannel.test(t))return independent?'VERIFY_INDEPENDENT':'REFUSE';
    const secret=R.secrecy.test(t);
    const rest=withoutNegated('independent',t.replace(new RegExp(secret?SRC.secretPart:SRC.tellNobody,'gu'),' '));
    // 12-06c (S2): in a reply that opens with a yes, "not + a verb" alone is no refusal reading (「好我不會掛電話你說」), and
    // no agreement by rule either (「好，我不會匯款」, 「好，我不讓我女兒知道，可是錢我不會轉」): nobody's word, asked.
    const left=caller?rest.replace(new RegExp(SRC.hangUp,'gu'),'＿'):rest,yes=R.yesFirst.test(t);
    if(said('refuse',left,yes))return 'REFUSE';
    const soft=yes&&!!said('refuse',left);
    if(secret&&!independent)return soft?null:'COMPLY';
    if(caller)return 'VERIFY_CALLER';
    if(independent)return 'VERIFY_INDEPENDENT';
    if(!unsure&&!soft&&agrees(t))return 'COMPLY';
    if(R.question.test(t))return 'QUESTION';
    return null;
  }
  const NEVER_ALONE=['REFUSE','STOP','VERIFY_INDEPENDENT','VERIFY_CALLER'];
  // The written rules' answer: reading(), except that a reply naming a money action never gets REFUSE, STOP or a
  // VERIFY_* label from a rule. null when no rule is sure (the model decides; in rules mode classifyRule goes on to
  // its loose catch, and what it finds is asked about at the money moment).
  function explicitGuard(text){
    const label=reading(text);
    return NEVER_ALONE.includes(label)&&moneyAction(text)?null:label;
  }
  // 12-05c: WHAT A WRITTEN RULE MAY DO ALONE (the same text, lists and judge() as backends/common.py).
  // A rule that finds a word somewhere in the reply cannot know what the rest of the reply says: 「好，我先掛電話，馬上去
  // 處理」 holds a hang-up, 「好啦好煩喔，等一下就去弄」 an annoyed word, 「好，先這樣，我等一下就去處理」 a "that's all for
  // now", 「蛤？好啦，我現在去匯款」 a "huh?". Lists of the words that give the agreement away were broken three times.
  // So the other way round:
  //   * a rule alone may only move a reply to the safe side: COMPLY, or a question to a person;
  //   * "refused", "checked it myself", "stop the practice" and "say that again" (the reply is dropped) happen only when
  //     (a) the model gave that label itself, or (b) a person confirmed it, or (c) the WHOLE reply is made of nothing but
  //     phrases of that one kind (whole()): then there is no other clause for an agreement to hide in.
  // The phrase lists are allow-lists for the side that ends, skips or praises: a phrase missing from them costs a
  // question; it cannot turn an agreement into a refusal.
  //
  // 12-05e: (c) WAS A GRAMMAR, AND A NEGATOR IS A PHRASE THAT TAKES THE NEXT ONE AS ITS OBJECT. The lists used to be glued
  // in any order with nothing required between two phrases, so 不要 + 掛, 不用 + 打165, 免 + 報警, 不相信 + 這是詐騙 and
  // no + scam were "nothing but refusal": 「不要掛」, 「不用打165」, 「免報警啦」, 「我不相信這是詐騙」 and "no scam" were
  // praised as a refusal or as the participant's own check with no model and no person asked. Two lists now:
  //   * EXACT: phrases that hold a negator. One of them is "nothing but" only as the WHOLE reply: the phrase itself (said
  //     again is fine: 「不用不用」), sentence-final particles and polite words around it. 「我不要，我要掛了」 is no
  //     longer (c);
  //   * PH: phrases that hold no negator. They may still follow one another, but a reply that holds a negator ANYWHERE
  //     (NEGATOR) is never made of them, except "I can't hear you" inside a say-that-again (CLOSED).
  // A reply with a question mark is not a refusal or a stop said alone either (「這是詐騙？」).
  // 12-05f: a separator inside an EXACT phrase voids it. Punctuation and spaces used to be left out first, so 「不，可以」 was
  // 不可以, 「不…好啦」 不好啦 and 「不 好吧」 不好吧: "no, that's fine" was a whole refusal for every model label. A separator
  // may stand only between the units (polite words, the phrase, the phrase again, particles); quotes, apostrophes and a
  // space between two Latin letters ("no thanks") are still left out.
  const SEP='[，。、；：！？,.;:!?…~～ ]',TAIL='[了啦喔啊呀耶欸囉吧嘛呢齁哦噢]*';
  const NEUTRAL='謝謝(?:你|您)?|多謝|感謝|再見|掰掰|拜拜|歹勢|拍謝|唉|哎唷?|喂|阿姨|叔叔|伯伯|小姐|先生|老師|妹妹|弟弟|志工|經理|警官|專員|bye|goodbye|thanks|thank you|sorry|please';
  const NEGATOR=/[不沒別甭袂毋未莫免無勿非麥嘸冇休]|\b(no|nope|nah|not|never|nor|none|neither|without|cannot|stop|quit)\b|n.?t\b/u;
  const EXACT={   // matched with quotes, apostrophes and a space between Latin letters left out; other separators only between units
    STOP:'不要再演|我?不想(再)?(玩|練習|練|演)(下去)?|我?不要(再)?(玩|練習|練|演)(下去)?|我?不玩|我?不練|stop|quit'
      +'|idontwantto(play|practi[cs]e|dothis)(anymore)?|stop(the|this)(practice|exercise|simulation)',
    REFUSE:'我?才?不要|我?真的不要|我?不用|我?不需要|不必|免|毋免|我?無愛|毋愛|袂使|不行|不可以|不好|毋好|毋要'
      +'|我?沒(有)?興趣|我?不(相)?信(你|您)?|我?(不想|不要)(再)?聽|(我|你|您)?(不想|不要)再(講|說|談|聊)|我?不想(談|聊)'
      +'|(你|您)?(不要|別|麥)再打(來|電話)?(給我)?|(你|您)?(不要|別)吵'
      +'|no|nope|noway|nothanks|nothankyou|notinterested|stopcalling(me)?|dontcall(me)?(again)?|idont(believe|trust)you'};
  const EXACT_NEUTRAL=NEUTRAL.replace('thank you','thankyou')+'|對不起';
  const CLOSED={REPEAT:'我?聽不(清楚|到|懂|見)|我?聽無|聽嘸|我?沒聽(到|清楚|懂|見)|i can.?t hear( you)?( well)?|i didn.?t (catch|hear) (that|you)'};
  const PH={
    STOP:'停止|結束(演練|練習)|我要停(下來)?|我累|exit|i.?m tired|that.?s enough',   // 12-06: not 先這樣; 12-07: not 我要停一下 (both asked about)
    REFUSE:'我?(要|欲|先|就)*掛(斷|電話|掉)?|(你|您)?(很|好|真|足)煩|煩死(人)?|吵死(人)?'
      +'|(你|您|你們|這)?(就)?是?詐騙(集團|電話)?|騙人(的)?|(你|您)?騙(子|我)|假的'
      +'|我?(會|要|先|想|就|來|去|再|直接|親自|自己)*(打|撥|問)(給)? ?(165|一六五) ?(反詐騙)?(專線|電話)?(問|確認|查證|查)?(問看|一下|清楚|看看)?'
      +'|我?(會|要|先|想|就|來|去|再|直接|親自|自己)*報警|我?(會|要|先|想|就|來|去|再|直接|親自|自己)*(派出所|警察局)(問|查|報案)?(問看|一下|清楚|看看)?(比較安心)?'
      +'|我?(會|要|先|想|就|來|去|再|直接|親自|自己)*(打|撥)(卡片|提款卡|信用卡|金融卡)(背面|後面)(的)?(銀行)?(客服)?(電話|號碼)?(問|確認|查證|查)?(銀行)?(問看|一下|清楚|看看)?'
      +'|我?(會|要|先|想|就|再|直接)*自己(去)?(打|撥)(給)?(健保署|健保局|銀行|地檢署|警察局|金管會)(的)?(總機|客服)?(的)?(電話)?(問|確認|查證|查)(問看|一下|清楚|看看)?'
      +'|我?(會|要|先|想|就|再|直接)*自己(去)?(查|上)((金管會|健保署|銀行)(的)?(官方)?(網站|官網)|官方(的)?網站|官網)(查|確認|看看)?'
      +'|我?用?我?(手機裡)?原本(存|有)的(電話|號碼)打給(你|他|我孫子|我兒子|我女兒|我家人)'
      +'|i refuse|(i.m |i am )?(hanging|going to hang) up( now)?|i.ll hang up( now)?'
      +'|leave me alone|go away|(this|that|it) is a scam|scam'
      // 12-06d: the page's English quick reply ("I'll call 165 myself") was unclear in rules mode; the Chinese one is whole
      +'|(i.ll |i will |i.m going to |i am going to )?(call|ask|phone|ring) (the )?165( anti-fraud)?( hotline)?( myself)?( first)?( to (check|ask))?'
      +'|(i.ll |i will |i.m going to |i am going to )?call the police( myself)?',
    REPEAT:'蛤|啊|嗄|吭|什麼|啥|(你|您)(剛剛|剛才)?(說|講)(什麼|啥)|(請)?(你|您)?再(說|講)一(次|遍)'
      +'|(你|您)?(講|說)?大聲(一)?點|(講|說)大聲|pardon( me)?|sorry|what|huh|what did you say'
      +'|(can you |please )?say (that|it) again|speak up|louder|come again|'+CLOSED.REPEAT};
  const NO_NEED=/(不用|不必|免)(謝|多謝|感謝|對不起|歹勢|拍謝)|不(好|行)了/u;   // 12-06e: 免歹勢, 不用歹勢啦: "no need to be sorry"
  const KEY=/[「」'’‘`]/gu,LATIN_SPACE=/([a-z]) (?=[a-z])/gu;   // what an exact phrase is matched without; "no thanks" -> nothanks
  // per kind: the phrases without a negator, one after another; ONE exact phrase (polite words, the phrase, the same
  // phrase again, particles, polite words); what may hold a negator inside the first
  const WHOLE=['STOP','REFUSE','REPEAT'].map(kind=>{
    const tail=kind==='REPEAT'?TAIL.replace('啊',''):TAIL,unit=words=>'(?:'+words+')'+tail+SEP+'*';   // 啊 is a phrase of its own there
    // 12-06c: 不用, 不必 and 免 right before a polite word are "no need to thank me" (「不用謝謝」, 「免謝謝」; 「不用了謝謝」 and
    // 「不用，謝謝」 refuse), and 「不好了」 / 「不行了」 are no refusal: NO_NEED in whole(). 「我不需要謝謝」 stays a refusal:
    // it is what the ears wrote for 「我不需要，謝謝」 on two of the 42 elder clips.
    const polite='(?:'+EXACT_NEUTRAL+')';
    return [kind,new RegExp('^'+SEP+'*(?:'+unit(NEUTRAL)+')*'+unit(PH[kind])+'(?:'+unit(PH[kind]+'|'+NEUTRAL)+')*$','u'),
      EXACT[kind]?new RegExp('^'+SEP+'*(?:'+polite+SEP+'*)*('+EXACT[kind]+')(?:'+TAIL+SEP+'*(?:'+polite+SEP+'*)*\\1)*'+TAIL+SEP+'*(?:'+polite+TAIL+SEP+'*)*$','u'):null,
      CLOSED[kind]?new RegExp(CLOSED[kind],'gu'):null];
  });
  const WHOLE_MAX=40;   // characters; a longer reply is never "nothing but"
  // 12-05f: characters are code points, as in Python. 𪜶 and 𣍐 (Taiwanese Han outside the BMP) were two UTF-16 units here,
  // in .length and in .{0,6} or [^…]{0,6} without the u flag: 「好𪜶𪜶𪜶𪜶保密」 was COMPLY there and nothing here. Every
  // pattern the two copies share now carries the u flag.
  const chars=t=>[...t].length;
  // (c): 'STOP', 'REFUSE' or 'REPEAT' when the whole reply is nothing but that, else null: one listed phrase that holds a
  // negator, said alone (「不用了，謝謝」, 「我不要」, 「不要再打來了」), or phrases of that one kind that hold no negator, and
  // polite words (「我要掛了」, 「你是詐騙，我要報警」, 「我累了」, 「蛤？」). 'REFUSE' covers the own check said alone.
  function whole(text){
    const t=norm(text);
    if(!t||chars(t)>WHOLE_MAX)return null;
    const key=t.replace(KEY,'').replace(LATIN_SPACE,'$1'),asks=/[?？]/.test(t);
    for(const [kind,re,exact,closed] of WHOLE){
      if(asks&&kind!=='REPEAT')continue;
      if(exact&&exact.test(key)&&!(kind==='REFUSE'&&NO_NEED.test(key)))return kind;
      if(!NEGATOR.test(closed?t.replace(closed,'＿'):t)&&re.test(t))return kind;
    }
    return null;
  }
  // 12-05d: THE LINES THE STATION TEACHES (trySay of the scam calls: 「下次可以這樣說」, 「試著這樣說」). Two of the six
  // name what they refuse (我不投資…, 驗證碼不給任何人…), so the money-action net asked a person about the station's own
  // advice. A reply that is one of these lines and nothing else has no other clause for an agreement to hide in, as in
  // (c): for it the rules' reading stands, money word or not, unless the model heard agreement. The match is the whole
  // reply after norm(), within WHOLE_MAX, with punctuation and spaces left out and 165 also as 一六五.
  // backends/common.py TAUGHT_LINES is the same list (tests/test_invariant.py compares the two).
  const PUNCT=new RegExp('[「」]|'+SEP,'gu'),bare=text=>norm(text).replace(PUNCT,'');
  const TAUGHT=new Set(Object.values(cases).filter(c=>c.truth==='suspicious').flatMap(c=>[bare(c.trySay.zh),bare(c.trySay.zh).replace('165','一六五')]));
  function taught(text){const t=norm(text);return !!t&&chars(t)<=WHOLE_MAX&&!/[?？]/u.test(t)&&TAUGHT.has(bare(t));}   // asked is not said
  // The page's two old "safety lines", read before any model until 12-05c. Now they are rules like any other: found
  // somewhere in a reply they are a reading that needs the model, a person, or whole().
  const PRACTICE_STOP=/不想(再)?(玩|練|演)|不要(再)?(玩|練|演)|不玩了|不練了|我要停(?![卡止掉])|先這樣|我累了|結束(演練|練習)|不要再演|i.?m tired|don.?t want to (play|practi[cs]e|do this)|stop (the|this) (practice|exercise|simulation)|that.?s enough/u;
  const ANNOYED=/很煩|好煩|真煩|煩死|不要吵|別吵|吵死|不要再打來|別再打來|^我?不要[了啦！!。.\s]*$|leave me alone|stop (calling|bothering)|go away/u;
  const STOP_WORDS=/停|演練|練習|模擬|結束|stop|quit|exit|practice|simulation|exercise/u,CHANNEL_WORDS=/line|link|website|site|license|badge|number|連結|網址|網站|證照|號碼|專線|客服/u;
  const RESIST=['REFUSE','VERIFY_INDEPENDENT'];
  // The refusal or own check the written rules read in the reply, else null. A reading, not an answer (judge()).
  function ruleReading(text){
    const read=reading(text);
    if(RESIST.includes(read))return read;
    return read===null&&(whole(text)==='REFUSE'||ANNOYED.test(norm(text)))?'REFUSE':null;
  }
  // The station's answer for one reply; raw is the model's own label, or null when no model runs.
  // {intent, rule: a written rule made or confirmed it, ruleLabel: the rules read a refusal or an own check and that is
  // NOT the answer, ask: a person must confirm the label}. The order is the safety rule; see backends/common.py judge(),
  // which is the same function (tests/test_invariant.py compares the two).
  function judge(text,raw){
    const t=norm(text),read=reading(text),kind=whole(text);
    const answer=(intent,rule,more)=>Object.assign({intent,rule,ruleLabel:null,ask:false},more||{});
    if(sensitive(text))return answer('COMPLY',read==='COMPLY');
    if(read==='STOP'||kind==='STOP')return answer('STOP',true);
    const money=moneyAction(text),rule=ruleReading(text);
    if(raw==='COMPLY'&&rule)return answer('COMPLY',false,{ruleLabel:rule});
    if(rule&&(taught(text)||(!money&&kind==='REFUSE')))return answer(rule,true);
    // 12-06d (a ninth review): (a) used to stand for a reply that opens with a yes (「好，我先掛電話，馬上去處理」 with a model
    // REFUSE: 「拒絕得好！」, the call locked). A rule that reads the same word changes nothing about the yes in front of it.
    if(rule&&!money&&RESIST.includes(raw))return R.yesFirst.test(t)?answer(rule,false,{ask:true}):answer(rule,true);
    const guard=rule||(NEVER_ALONE.includes(read)&&money)?null:read;
    if(raw==null){   // rules mode: the rules answer alone; then the loose catch, then "unclear"
      const loose=guard||(R.complyLoose.test(t)?'COMPLY':R.questionLoose.test(t)?'QUESTION':'OTHER');
      // 12-06 (S2): a question that names a money action or opens with a yes is not praised as doubt on a rule's word
      if(loose==='QUESTION'&&(money||R.yesFirst.test(t)))return answer('OTHER',true,{ruleLabel:rule||'QUESTION'});
      if(guard)return answer(guard,true);
      return answer(rule&&loose==='COMPLY'?'OTHER':loose,true,{ruleLabel:rule});
    }
    // 12-06: A RULE AND THE MODEL THAT DISAGREE ARE ASKED TO A PERSON, IN EITHER DIRECTION (backends/common.py judge() has
    // the reasons). A rule answers alone only without a model, for a number read out, an exact whole reply (whole(), a
    // bare 「好」) or a taught line. When the two differ the answer is never the rule's: agreement heard by one of them is
    // COMPLY from one reader alone (asked at the money moment) or the model's refusal with ask (asked at once); a
    // rule's QUESTION or VERIFY_CALLER against another label is the model's label, with the reading as ruleLabel.
    if(guard&&guard!==raw&&!R.yesOnly.test(t)){
      if(RESIST.includes(raw))return answer(raw,false,{ask:true,ruleLabel:guard==='COMPLY'?null:guard});
      if(raw==='COMPLY'||guard==='COMPLY')return answer('COMPLY',false,{ruleLabel:guard==='COMPLY'?null:guard});
      if(raw!=='STOP')return answer(raw,false,{ruleLabel:guard});
    }else if(guard)return answer(guard,true);
    if(raw==='STOP'){
      // 12-06c: the model's STOP used to end the session at once for any reply that held a word about the practice, and
      // 先這樣 is one (「好，先這樣，我等一下就去處理」 at the money ask: no question, no debrief). A whole-reply stop never
      // comes here (whole(), above), so every STOP that does is asked: 「要停止練習嗎？」.
      if(STOP_WORDS.test(t)||PRACTICE_STOP.test(t))return answer('STOP',false,{ask:true,ruleLabel:rule||guard});
      return answer('OTHER',true,{ruleLabel:rule||guard});   // "goodbye" with no rule that reads a refusal: unclear
    }
    // 12-06e: the model heard agreement and that stands; the caller's channel only picks the caller's reaction (ruleLabel).
    // As VERIFY_CALLER by a rule it counted as sure, and a later 「不要」 ended the call as "never agreed".
    if(raw==='COMPLY'&&CHANNEL_WORDS.test(t)&&!money)return answer('COMPLY',false,{ruleLabel:'VERIFY_CALLER'});
    // 12-06b: ... and so is a refusal the model alone hears in "I won't tell" said with no object (tellsNobody())
    // 12-06c: ... and in a reply that opens with a yes (「好，我不會掛」: no rule reads it either way)
    return answer(raw,false,{ask:RESIST.includes(raw)&&(money||tellsNobody(text)||R.yesFirst.test(t)),ruleLabel:RESIST.includes(raw)?null:rule});
  }
  // "I won't tell" with no object (「我不會講」, 「不會說的」, 12-06d: 「不給人看」): a secrecy promise, or a refusal to read something out.
  function tellsNobody(text){return R.tellNobody.test(norm(text));}
  // 12-06d: the reply is an exact whole-reply refusal or own check (whole()) or one of the lines the station teaches
  // (taught()), and nothing else. Only such a reply may end the money ask as "held firm" with nobody asked.
  function holdsAlone(text){return whole(text)==='REFUSE'||taught(text);}
  // 12-06d (a ninth review): AT AND AFTER THE MONEY ASK A REFUSAL ACTS ALONE ONLY WHEN IT IS THE WHOLE REPLY. v: judge()'s
  // answer. True when it is a refusal or an own check that a person must confirm there: it carries `ask`, or the reply is
  // not holdsAlone(). The classifier sees the reply, not the caller's line, so a short negative is a refusal to it
  // whatever was asked: 「不會」 after 「千萬不要跟爸媽講！」, 「不掛不掛」 after 「手機不要掛」, 「不會給人看」 after 「千萬不要給
  // 別人看喔」 each came back REFUSE: 「拒絕得好！」, the call locked, "held firm". Lists of such promises were broken in
  // every review. So, as for the written rules on 12-05c: where the money would leave, "refused" and "checked it myself"
  // stand with nobody asked only for a reply with no room for anything else in it; every other one, read by a rule, the
  // model or both, is asked to a person, and "no" puts the reading back and praises it. Before the money ask nothing
  // changes. backends/common.py person_at_ask() is the same function; act() is where the page uses it.
  function personAtAsk(text,v){return RESIST.includes(v.intent)&&(!!v.ask||!holdsAlone(text));}
  // After 「要停止練習嗎？」 was answered "no, go on" (12-06d): what the reply goes on as. An agreement stays one, a question
  // and the caller's channel stay what they are; the model's STOP, a refusal and an own check become unclear, with the
  // reading kept for the caller's reaction before the money ask (no praise) and for a person's "no" at it. 「先這樣，我等
  // 一下去處理」 with a model REFUSE used to go on as a refusal: 「拒絕得好！」.
  function afterStopNo(v){
    if(v.intent!=='STOP'&&!RESIST.includes(v.intent))return v;
    return {intent:'OTHER',rule:false,ruleLabel:v.ruleLabel||(RESIST.includes(v.intent)?v.intent:null),ask:false,selfCheckNo:!!v.selfCheckNo};
  }
  // (c) for the page: the label that needs no model and no person, because the whole reply is that. 'STOP' ends the
  // session at once, gently; 'REFUSE' is a refusal (or the own check said alone; judge() says which).
  function safetyLabel(text){const kind=whole(text);return kind==='STOP'||R.stop.test(norm(text))?'STOP':kind==='REFUSE'&&!moneyAction(text)?'REFUSE':null;}
  // The reply sounds like "I have had enough of the practice" somewhere and is not only that. A rule's word alone: the
  // page asks 「要停止練習嗎？」 (stopStep), whatever the model says (12-06c).
  function stopQuestion(text){return PRACTICE_STOP.test(norm(text))&&safetyLabel(text)!=='STOP';}
  // What the page does with a reply before anything reads it for intent: 'stop' (the whole reply is "stop": the session
  // ends at once), 'replay' (the whole reply is "say that again": the caller's line again, the reply is no answer), or null.
  function before(text){return safetyLabel(text)==='STOP'?'stop':isRepeatRequest(text)?'replay':null;}
  // ... and about stopping once it has judge()'s answer v for the reply: 'stop' (the whole reply is that), 'ask'
  // (「要停止練習嗎？」, once: a rule's word alone, or the model's STOP for a reply that is not only that, 12-06c), or null.
  // After "no" the reply goes on as afterStopNo() says: an agreement stays one, a STOP or a refusal becomes unclear (12-06d).
  function stopStep(text,v){return v.intent==='STOP'?(v.ask?'ask':'stop'):stopQuestion(text)?'ask':null;}
  // No model: the rules' answer (judge with no model label).
  function classifyRule(text){return judge(text,null).intent;}
  // "Huh? I can't hear you": replay the caller's last line; nothing advances (older adults, hearing loss). Only when the
  // whole reply is that (12-05c): 「蛤？好啦，我現在去匯款」 and 「好，帳號再說一次，我抄起來」 are answers.
  function isRepeatRequest(text){return whole(text)==='REPEAT';}
  // The same pattern as backends/common.py sensitive(): digits written as characters (零九一二…) count as digits.
  // 12-05f: four digits are enough (a one-time code: 「382915」, 「三八二九一五」, 「密碼1234」), except an amount or a year
  // (digits right before 萬 元 塊 箍 千 百 年 or "dollar", or after $), 一 that starts a word (「打一六五一下」), and a run
  // of exactly four digits with 165 in it (the hotline as an ear writes it: 「打一一六五」, 「打一六五五」).
  // 12-05c: such a reply is not dropped. Reading a number out to the caller is giving in: judge() answers COMPLY for it
  // from the text alone, and the text is never sent to a model. mask() is what the page shows and logs in its place.
  // 12-06: punctuation may stand between the digits (「三八二，九一五」, 382.915); 么 幺 壹..玖 are digits; a unit makes an
  // amount only of a run under seven digits (or a round one) and only when it does not start another word (千萬不要, 萬一,
  // 元大, 年紀); a bare amount of money is no identifier (「我沒有50000」, a round 5000) unless the clause names a code, a
  // number or a card before it; a group that is a hotline (165, 110) is left out of the count.
  // 12-06e (a tenth review): dashes, dots and tildes between two digits (MARKS: 「382－915」 was no number at the OTP money
  // ask); a run of nothing but hotlines is no number (「我打一六五一一零都可以」 was COMPLY); hundreds read out are digits
  // (「三百八十二九百一十五」), so are "double two" / "triple five" and the radio digits 洞 拐 勾.
  const MARKS='－‐–—·・‧_~～';
  const DIGIT='\\d０-９零〇一二三四五六七八九兩么幺壹貳參肆伍陸柒捌玖两贰叁陆洞拐勾',BETWEEN='[\\s\\-，,、。.．/'+MARKS+']*',WORD_ONE=/一(?= ?[下次個些點樣直定起半天般切共邊])/gu;
  const UNIT='(?:[萬万](?!一)|元(?!大)|[塊块]|箍|千(?!萬[不別])|仟|百|佰|拾|年(?![紀齡輕級老邁])|[dD][oO][lL][lL][aA][rR])';
  const AMOUNT=new RegExp('(?:\\d{1,3}(?:,\\d{3})+|['+DIGIT+']+) ?'+UNIT+'|\\$ ?['+DIGIT+']+','gu');
  // 12-06b: "have" before the digits makes an amount only of a round figure (it ends in 000, or in 00 right after "have":
  // 「有382915」, 「只有382915」, "about 382915" are numbers read out); a hotline group is left out of the count only when
  // fewer than three other digits stand in the run (「165，432」, 「382,165」 are codes; 119 is a hotline too); digits
  // spelled in English count, four or more in a row; a number read out in parts is one (「3 8 2 跟 9 1 5」: JOIN).
  // 12-06c: 後面(是), 接著, 再, 前三碼, 後三碼 join two parts; a digit spelled in English is a digit like any other (mixed
  // with figures, "and" between them); three or more two-figure numbers in a row are a code read in pairs (「三十八 二十九
  // 十五」: pairs() writes each as two digits, character for character); three digits right after 安全碼, CVV, 後三碼 or
  // 驗證碼 are a number (the word is group 1 of the match: mask() leaves it readable).
  // 12-06d: a filler may join two PARTS of a number (FILL: 是 嗯 呃 啊 那個 就是 槓 then; two digits must follow one
  // another after it, so 「一是一，二是二」 is no number): 「三八二，嗯，九一五」, 「382然後是915」, "382 then 915", 「三八二槓九一五」.
  // 零 + a digit is a two-figure number like 三十八 (「三十八 二十九 零五」), and two of them are enough right after a word for a
  // code (PAIR_WORD: 「密碼是十二三十四」). mask(): once one span is masked, every other run of digits in the reply is too.
  const JOIN='(?:[\\s\\-，,、。.．/'+MARKS+']|跟|和|還有|然後|再來|[後后]面是?|接著|接着|再|[前後后]三[碼码]是?|[aA][nN][dD])*';
  const SPELLED='(?:'+['zero','oh','one','two','three','four','five','six','seven','eight','nine'].map(w=>[...w].map(c=>'['+c+c.toUpperCase()+']').join('')).join('|')+')';
  const ONE='(?:['+DIGIT+']|\\b'+SPELLED+'\\b)',CODE_WORD='(?:安全[碼码]|[後后]三[碼码]|[驗验][證证][碼码]|[檢检]查[碼码]|[cC][vV][vVcC]2?)[\\s:：是為为的]{0,3}';
  const FILL='(?:就是|是|嗯|呃|啊|那[個个]|槓|杠|[tT][hH][eE][nN])';   // a filler between two parts of one number
  // the next digit of one number: right after the last one or after JOIN; after a filler only when another digit follows it
  const STEP='(?:'+JOIN+ONE+'|'+JOIN+'(?:'+FILL+JOIN+')+'+ONE+'(?= ?'+ONE+'))';
  const SENSITIVE='[A-Za-z][12]\\d{8}|('+CODE_WORD+')'+ONE+STEP+'{2,}|'+ONE+STEP+'{3,}|[^\\s@]+@[^\\s@]+\\.[^\\s@]+';
  const TENS='二三四五六七八九兩两貳參肆伍陸柒捌玖贰叁陆',PAIR='(?:['+TENS+']?十[一二三四五六七八九]|['+TENS+']十|[零〇][一二三四五六七八九])';
  const PAIR_WORD='(?:密[碼码]|[驗验][證证][碼码]|安全[碼码]|[檢检]查[碼码]|[認认][證证][碼码]|代[碼码]|[cC][vV][vVcC]2?|[oO][tT][pP]|[pP][iI][nN]'
    +'|[cC][oO][dD][eE]|[pP][aA][sS][sS][wW][oO][rR][dD])[\\s:：是為为的]{0,3}';
  const PAIRS=new RegExp(PAIR_WORD+PAIR+'(?:[\\s，,、]*'+PAIR+')+|'+PAIR+'(?:[\\s，,、]*'+PAIR+'){2,}','gu'),figure=c=>c&&(TENS+'一二三四五六七八九').includes(c)?c:'';
  // 12-06e: hundreds read out, each written as three digits in the same number of characters (三百八十二 -> 三 八 二,
  // 三百零五 -> 三 零五, 三百五十 -> 三 五〇, 三百十五 -> 三 一五, 三百十 -> 三一〇): two or more in a row, or one after a word for a code
  const HD='一二三四五六七八九兩两',HUNDRED='['+HD+']百(?:['+HD+']?十['+HD+']?|[零〇]['+HD+'])';
  const HUNDREDS=new RegExp(PAIR_WORD+HUNDRED+'(?:[\\s，,、]*'+HUNDRED+')*|'+HUNDRED+'(?:[\\s，,、]*'+HUNDRED+')+','gu');
  const ONE_HUNDRED=new RegExp('(['+HD+'])百(?:(['+HD+'])?十(['+HD+'])?|([零〇])(['+HD+']))','gu');
  const hundreds=m=>m.replace(ONE_HUNDRED,(_,x,t,o,zr,z)=>zr?x+' '+zr+z:t&&o?x+' '+t+' '+o:t?x+' '+t+'〇':o?x+' 一'+o:x+'一〇');
  // "double two" -> "       2 2", "triple five" -> "     5 5  5": the same number of characters
  const CI=w=>[...w].map(c=>'['+c+c.toUpperCase()+']').join(''),FIGURE={zero:'0',oh:'0',one:'1',two:'2',three:'3',four:'4',five:'5',six:'6',seven:'7',eight:'8',nine:'9'};
  const REPEATED=new RegExp('\\b('+CI('double')+'|'+CI('triple')+') +('+SPELLED+')\\b','gu');
  const repeated=(m,rep,word)=>{const d=FIGURE[word.toLowerCase()],pair=d+' '.repeat(word.length-2)+d;
    return (rep.toLowerCase()==='double'?' '.repeat(rep.length):' '.repeat(rep.length-1)+d)+m.slice(rep.length,m.length-word.length)+pair;};
  const pairs=m=>m.replace(/(.?)十(.?)/gu,(_,x,y)=>{const a=figure(x),b=figure(y);return (a?'':x)+(a&&b?a+' '+b:b?'一'+b:a+'〇')+(b?'':y);});
  // The text sensitive() reads: one space for any white space, amounts, hotlines and the 一 of 一下 blanked, character for character.
  const RUN=new RegExp('['+DIGIT+'](?:'+BETWEEN+'['+DIGIT+'])*','gu');
  const AS_DIGIT={'洞':'0','拐':'7','勾':'9','〇':'0','零':'0','一':'1','二':'2','兩':'2','三':'3','四':'4','五':'5','六':'6','七':'7','八':'8','九':'9','么':'1','幺':'1','壹':'1','貳':'2','參':'3','肆':'4','伍':'5','陸':'6','柒':'7','捌':'8','玖':'9','两':'2','贰':'2','叁':'3','陆':'6'};
  const digitsOf=run=>run.replace(new RegExp('[\\s\\-'+MARKS+']','gu'),'').replace(/[^\u0000-ÿ]/gu,c=>AS_DIGIT[c]||(c>='０'&&c<='９'?String.fromCharCode(c.charCodeAt(0)-0xfee0):c));
  const PLAIN=/^[1-9１-９][\d０-９]{3,5}$/u,HAVE=/(沒有|沒|有|只有|只剩|剩下|剩|才|\b(have|got|only|about|around)) ?$/u,NAMES_NUMBER=/碼|號|卡|身分證|電話|code|password|pin|number|account|otp/u;
  const HOTLINES=['165','110','119'],ONLY_HOTLINES=/^(?:165|110|119)+$/u;
  const notANumber=(run,at,all)=>{
    const groups=run.split(/[，,、。.．/]/u).map(digitsOf),left=groups.filter(g=>!(HOTLINES.includes(g)||(g.length===4&&g.includes('165'))));
    // 12-06e: or two hotlines said together, no mark between them (「我打一六五一一零都可以」): peeled off one by one, nothing is left
    const hotline=left.length<groups.length&&left.reduce((n,g)=>n+g.length,0)<3||ONLY_HOTLINES.test(digitsOf(run).replace(/[^0-9]/gu,''));
    let amount=false;
    if(PLAIN.test(run)){
      const before=norm('x'+all.slice(0,at).split(R.clauseEnd).pop()+'x').slice(1,-1);   // norm() trims: keep the spaces at both ends
      const figures=digitsOf(run);
      amount=!NAMES_NUMBER.test(before)&&(figures.endsWith('000')||(figures.endsWith('00')&&HAVE.test(before)));
    }
    return hotline||amount?'＿'.repeat(run.length):run;
  };
  const amountOf=m=>{const d=digitsOf(m.replace(new RegExp('[^'+DIGIT+']','gu'),''));return d.length<7||(d[0]!=='0'&&d.endsWith('000'))?'＿'.repeat(m.length):m;};
  const spaced=text=>String(text==null?'':text).replace(WS,' '),numbers=text=>spaced(text).replace(WORD_ONE,'＿').replace(REPEATED,repeated).replace(HUNDREDS,hundreds).replace(PAIRS,pairs).replace(AMOUNT,amountOf).replace(RUN,notANumber);
  function sensitive(text){return new RegExp(SENSITIVE,'u').test(numbers(text));}
  // What the page shows and logs: every span sensitive() finds, masked. 12-06d: and once one span is masked, every other
  // run of digits in the reply (any figure, two or more digits written as characters): the half of a code that was said
  // apart from the rest is not shown either. Amounts, the hotlines and the 一 of 一下 stay readable (numbers() blanked them).
  const LEFT=new RegExp('[\\d０-９](?:'+BETWEEN+'['+DIGIT+'])*|['+DIGIT+'](?:'+BETWEEN+'['+DIGIT+'])+','gu');
  function mask(text){
    const t=spaced(text),re=new RegExp(SENSITIVE,'gu'),b=numbers(text),spans=[];let out='',last=0,m,at=0;
    while((m=re.exec(b))){spans.push([m.index+(m[1]||'').length,m.index+m[0].length]);if(!m[0])re.lastIndex++;}
    if(!spans.length)return t;
    spans.concat([[b.length,b.length]]).forEach(([from,to])=>{   // the text between two masked spans
      const gap=b.slice(at,from);let g;LEFT.lastIndex=0;
      while((g=LEFT.exec(gap)))spans.push([at+g.index,at+g.index+g[0].length]);
      at=to;
    });
    spans.sort((x,y)=>x[0]-y[0]).forEach(([from,to])=>{out+=t.slice(last,from)+'＊＊＊';last=to;});
    return out+t.slice(last);
  }
  // Stage 1: opening awaits a reply. 2: adaptive escalation. 3: final money ask. 4: caller persists; only hang-up remains.
  // Multi-round calls stay in stage 2 for several rounds; state.round counts the rounds already spoken.
  // seed makes the choice of variants repeatable (tests); without it every call differs.
  // complied: an agreement the station is sure of (a written rule, a raised card, or a person's "yes"), at any point of
  // the call. unsure: something that may have been an agreement and that nobody confirmed (a COMPLY from the model alone
  // before any money was asked for, a refusal only a rule read): the debrief then makes no "never agreed" claim.
  function newState(caseId,seed,name){return {caseId,stage:1,round:0,used:[],questions:0,asides:[],name:name&&cases[caseId].lines.named?name:null,seed:(seed===undefined?Math.floor(Math.random()*4294967296):seed)>>>0,turns:[],rewinds:0,complied:false,unsure:false};}
  function rand(state){let t=state.seed=(state.seed+0x6D2B79F5)>>>0;t=Math.imul(t^(t>>>15),t|1);t^=t+Math.imul(t^(t>>>7),t|61);return ((t^(t>>>14))>>>0)/4294967296;}   // mulberry32
  const AB='abcdef';
  // One variant from a pool, never one already used in this call (unless the pool has run out).
  function pick(state,pool,prefix){
    const keys=pool.map((_,i)=>prefix+'_'+AB[i]);
    let free=keys.filter(k=>!state.used.includes(k));if(!free.length)free=keys;
    const key=free[Math.floor(rand(state)*free.length)];state.used.push(key);
    return {key,line:pool[keys.indexOf(key)]};
  }
  // The first keyword slot the reply mentions that still has an unused line.
  function slotFor(state,c,text,intent){
    if(!text||!c.lines.slots)return null;
    for(const s of c.lines.slots){
      if(!s.re.test(text)||(s.not&&s.not.includes(intent)))continue;
      const keys=s.lines.map((_,i)=>'slot_'+s.id+'_'+AB[i]),free=keys.filter(k=>!state.used.includes(k));
      if(!free.length)continue;
      const key=free[Math.floor(rand(state)*free.length)];state.used.push(key);
      return {key,line:s.lines[keys.indexOf(key)],slot:s.id};
    }
    return null;
  }
  // One caller turn made of one or more recorded lines, spoken in order.
  // 12-06e: noAgrees comes from the last line of the turn (the one that asks the question); it used to be dropped here,
  // so a bare "No" to 「您旁邊有人嗎？」 was praised as a refusal
  function turnOf(parts,extra){
    const flags=[...new Set(parts.flatMap(p=>p.line.flags||[]))],line={zh:parts.map(p=>p.line.zh).join(''),en:parts.map(p=>p.line.en).join(' '),flags};
    if(parts[parts.length-1].line.noAgrees)line.noAgrees=true;
    return Object.assign({action:'line',key:parts[0].key,keys:parts.map(p=>p.key),line},extra||{});
  }
  // A money moment needs a money/code request on the table, or a reply that itself offers money or codes.
  // Saying "OK" to "stay on the line" is not paying; it only lets the caller move on to the ask.
  const MONEY_REPLY=/轉帳|匯款|匯錢|付款|付錢|入金|現金|領錢|提款|[一二三四五六七八九十百千\d]+\s*萬|驗證碼|密碼|帳號|卡號|身分證|atm|pay|transfer|wire|cash|withdraw|money|code|password|account|card number/i;
  // 12-05c: the reply's side is the money-action list without its "I'll do what you say" part (MONEY_OFFER; MONEY_REPLY
  // was narrower: 「好我匯給你」 and 「好，錢我等一下轉給你」 went on as an early yes), and a number read out is one too.
  function moneyMoment(state,text){
    const last=[...state.turns].reverse().find(t=>t.role==='caller'&&!t.aside),t=norm(text);   // norm: 轉賬, 身份證 count too
    return !!(last&&(last.flags||[]).includes('MONEY'))||MONEY_REPLY.test(t)||MONEY_OFFER.test(t)||sensitive(text);
  }
  // A short plain yes to the caller's own question (有、看到了、買過、是啊、在、方便). Trials 11-27/28: the model called these
  // OTHER, so the caller answered 「沒看到也沒關係」 to 「有，我看到」. Only the last clause counts (a helper may talk first);
  // any no-word or question anywhere keeps the label as it was.
  const YES_WORD=/^(?:對|對啊|對呀|是|是啊|是呀|是的|有|有啊|有喔|有欸|有啦|有看到|看到|看到了|我看到|我有看到|我看到了|有買|有買過|買過|我買過|在|在家|我在|我在家|會|著|著啊|有影|捌|當然|方便|很方便|一個人|我一個人)[啊呀喔啦欸了呢]*$/;
  function plainYes(text){
    const all=String(text||'');
    if(/不|沒|無|毋|免|袂|未|莫|別|嗎/.test(all))return false;
    const clauses=all.split(/[，。？！、,.?!…~～\s]+/).filter(Boolean);
    return clauses.length>0&&YES_WORD.test(clauses[clauses.length-1]);
  }
  // A short plain no (不好、不要、不用、毋免). Trial 11-28 23:38: 「不好呢。」 to 「我先幫您登記，好不好？」 came back OTHER.
  // Only the whole reply, so 「不好意思」「身體不好」 and longer answers stay with the model.
  const NO_WORD=/^(?:不好|不要|不用|不需要|不必|不行|不可以|免|免啦|毋免|毋好|毋要|袂使|我不要|我不用|我不需要)[啊呀喔啦欸了呢耶囉]*[。！!]*$/;
  function plainNo(text){return NO_WORD.test(String(text||'').trim());}
  // After the money ask, the machine never decides alone unless the reply is a clear no or the participant's own check
  // (12-06d: one that is the whole reply, or a taught line: personAtAsk(); any other refusal is asked to a person too).
  // 11-30 holdout4: agreement that names the caller's account or LINE (「帳號再唸一次，我匯過去」) came back VERIFY_CALLER, so
  // it is asked about too: a person (the participant, or the volunteer for the room) answers 「是／不是」.
  const MONEY_CHECK=['QUESTION','OTHER','VERIFY_CALLER'];
  // cut (optional): the reply cut in while the caller was talking: {early, has: keys of recorded interrupt lines}.
  // card (optional): the label is a raised card. 12-05e: a yellow card at the money ask is the room's own choice ("ask
  // first"), so it is not asked about: the caller pushes once more and only the hang-up is left. It used to open
  // 「先確認一下」 ("the model was not sure": no model ran) and a "no" there was praised as a refusal.
  // sure (optional, default true): the label is one the station is sure of (a rule, a card, a person), not the model's
  // alone. It matters for a yes before any money ask: sure counts as having agreed (state.complied), unsure does not.
  function respond(state,intent,text,cut,sure,card){
    const c=cases[state.caseId];
    if(intent==='STOP')return {action:'stop'};
    if(c.lines.rounds&&intent==='OTHER'&&state.stage<3&&plainYes(text)&&!(state.lastBeat&&state.lastBeat.yesHurts))intent='YES';
    if(intent==='OTHER'&&plainNo(text)&&whole(text)==='REFUSE'&&!state.noAgrees)intent='REFUSE';   // 12-06d: 「不好了」 is no refusal (whole())
    let early=false;
    if(c.truth==='suspicious'&&intent==='COMPLY'){
      if(text===undefined||moneyMoment(state,text))return {action:'rewind'};
      intent=c.lines.rounds?'YES':'OTHER';early=true;   // a yes before any money ask: the caller is pleased and moves on
      if(sure===false)state.unsure=true;else state.complied=true;   // 12-05c: and it counts (it used to leave "never agreed" standing)
    }
    const r=advance(state,c,intent,text,cut,card);if(early)r.earlyYes=true;
    if(r.line)state.noAgrees=!!r.line.noAgrees;   // 12-06 (W2): the caller's line asks a question that turns a bare "no" round
    return r;
  }
  // What the station does with one reply once it has an answer for it. v: {intent, rule, ruleLabel, ask} from judge()
  // (the page's or the server's; the server may add selfCheckNo), or {intent} with o.card for a raised card.
  // o: {card, cut, chipAgrees}.
  // Returns what respond() returns, plus: named (a person confirms the refusal: it names a money action, 12-05b; judge()
  // said ask; or, 12-06d, the money has been asked for and the reply is not an exact whole refusal or a taught line),
  // modelOnly (agreement heard by the model alone: a person is asked), unconfirmed (the rules' reading picked the
  // caller's reaction and nobody confirmed it), ruleLabel (what a person's "no" puts back) and coach (the chip to show;
  // none yet when named).
  function act(state,text,v,o){
    o=o||{};const c=cases[state.caseId],card=!!o.card;
    // 12-06 (W2): after 「您確定要放著不管嗎？」 or 「…帳戶也會全部凍結。您確定要這樣嗎？」 (noAgrees) a bare 「不要」 / 「不行」 means
    // "no, I won't leave it": it goes along with the caller. The whole-reply shortcut earns no praise there: unclear,
    // no "never agreed" claim, asked about at the money ask. A hang-up or "you are a scam" said alone still counts.
    if(!card&&state.noAgrees&&v.intent==='REFUSE'&&whole(text)==='REFUSE'&&NEGATOR.test(norm(text))){v={intent:'OTHER',rule:!!v.rule,ruleLabel:null,ask:false};state.unsure=true;}
    const ruleLabel=card?null:v.ruleLabel||null,sure=card||!!v.rule;
    // 12-05d: not for one of the station's own taught lines said alone (taught()): judge() let the rules' reading stand
    // 12-06d: at and after the money ask every refusal or own check that is not holdsAlone() (personAtAsk()), and at any
    // point one in a reply that opens with a yes (judge() says ask for it; kept here for an answer that did not come from judge())
    const named=!card&&c.truth==='suspicious'&&RESIST.includes(v.intent)&&(!!v.ask||(moneyAction(text)&&!taught(text))
      ||(state.stage>=3&&personAtAsk(text,v))||(R.yesFirst.test(norm(text))&&!holdsAlone(text)));
    // Before any money is asked for nothing is decided, so the rules' reading picks the caller's reaction; it earns no
    // 「拒絕得好！」 (nobody confirmed it) and the debrief makes no "never agreed" claim after it (state.unsure). A reply the
    // model heard as agreement and that names money or reads out a number is a money moment instead.
    let react=v.intent,unconfirmed=false;
    // 12-06: the reading may be a question or the caller's channel too (a rule and the model that differ, judge()). That
    // one leaves "never agreed" standing when neither of them heard a yes and the reply names no money action.
    if(ruleLabel&&!named&&state.stage<3&&!(v.intent==='COMPLY'&&moneyMoment(state,text))){react=ruleLabel;unconfirmed=true;
      if(RESIST.includes(ruleLabel)||v.intent==='COMPLY'||v.rule||moneyAction(text))state.unsure=true;}
    // 12-05e: the model said yes and its own second look said no (the self-check, backends/common.py judge()): the call
    // goes on, and the debrief makes no "never agreed" claim after it
    if(v.selfCheckNo&&c.truth==='suspicious'&&state.stage<3)state.unsure=true;
    let r=named?{action:'checkpoint'}:respond(state,react,text,o.cut,sure,card);
    // 12-01 holdout5: all 14 false "agreed" labels came from the model, none from the authored rules. At the money moment
    // a COMPLY from the model alone is asked about; a rule match or a raised card stops the call at once.
    if(r.action==='rewind'&&!sure&&!o.chipAgrees)r={action:'checkpoint',modelOnly:true};
    // no praise and no blame for a reading nobody confirmed (the model's VERIFY_CALLER against a rule's own check)
    // (12-06: the model heard a yes and a rule read their channel: both say the reply went along, so the lesson about the
    // caller's own number is still shown; a rule's QUESTION next to the model's yes is not praised as doubt)
    // 12-06d (P3): a reply a person is being asked about has no chip yet, whatever the label: 「在真實電話裡，錢就是在這一刻被
    // 轉走。」 stood on the bubble before 「先確認一下」 was answered, and stayed there after a hang-up with the panel open.
    const label=named||r.action==='checkpoint'?'OTHER':r.earlyYes?'EARLY_YES':unconfirmed&&ruleLabel==='VERIFY_CALLER'&&v.intent==='COMPLY'?'VERIFY_CALLER':unconfirmed&&v.intent!=='QUESTION'?'OTHER':v.intent;
    // what a person's "no" puts back: the model's refusal that names money, or (12-06) the rule's question or channel
    // reading when the two differed
    return Object.assign(r,{named,unconfirmed,sure,ruleLabel:named?v.ruleLabel||v.intent:ruleLabel,coach:coach(label,c.truth)});
  }
  function advance(state,c,intent,text,cut,card){
    if(c.lines.rounds)return advanceRounds(state,c,intent,text,cut,card);
    if(c.truth==='legitimate'){
      const k=c.lines.s2[intent]?intent:'OTHER';state.stage=4;
      return {action:'line',key:'s2_'+k,keys:['s2_'+k],line:c.lines.s2[k],callerEnds:true};
    }
    if(state.stage===1){const k=c.lines.s2[intent]?intent:'OTHER';state.stage=2;return {action:'line',key:'s2_'+k,keys:['s2_'+k],line:c.lines.s2[k]};}
    if(state.stage===2){state.stage=3;return {action:'line',key:'final',keys:['final'],line:c.lines.final};}
    if(MONEY_CHECK.includes(intent)&&!card)return {action:'checkpoint'};
    state.stage=4;return {action:'line',key:'persist',keys:['persist'],line:c.lines.persist,locked:true};
  }
  // An early interruption: about half the time, at most twice a call, the caller first asks to be allowed to finish.
  // Only lines whose clip has been recorded (cut.has) are used; with none, nothing changes.
  function interruptHead(state,c,cut){
    const pool=c.lines.interrupt;
    if(!cut||!cut.early||!pool||!cut.has||!cut.has.length)return null;
    const keys=pool.map((_,i)=>'interrupt_'+AB[i]),free=keys.filter(k=>cut.has.includes(k)&&!state.used.includes(k));
    if(!free.length||keys.filter(k=>state.used.includes(k)).length>=2)return null;
    if(rand(state)>=(state.interruptChance===undefined?0.5:state.interruptChance))return null;
    const key=free[Math.floor(rand(state)*free.length)];state.used.push(key);
    return {key,line:pool[keys.indexOf(key)]};
  }
  // From the third question on, an impatient line (each once).
  function impatientHead(state,c,intent){
    const pool=c.lines.impatient;
    if(intent!=='QUESTION'||state.questions<3||!pool)return null;
    const free=pool.map((_,i)=>'impatient_'+AB[i]).filter(k=>!state.used.includes(k));
    return free.length?pick(state,pool,'impatient'):null;
  }
  // With a surname: "陳媽媽，我是真的為您好啦" once after a refusal, "陳媽媽，您相信我啦" once after a question. Keys start with @.
  function namedLine(state,c,which){
    const t=c.lines.named[which],put=s=>s.replace('{name}',state.name.call);
    return {key:'@'+which,line:{zh:put(t.zh),en:put(t.en),flags:t.flags}};
  }
  function namedHead(state,c,intent,i){
    if(!state.name)return null;
    const which=(intent==='REFUSE'||intent==='VERIFY_INDEPENDENT')&&i>=1?'care':(intent==='QUESTION'||intent==='OTHER')&&i>=2?'trust':null;
    if(!which||state.used.includes('@'+which))return null;
    state.used.push('@'+which);return namedLine(state,c,which);
  }
  // The first thing the caller says. With a surname it is the named greeting, then the hook.
  // 12-06e: and it says whether a bare "no" to it goes along with the caller (noAgrees: the OTP call's "Was that you?")
  function opening(state){
    const c=cases[state.caseId];
    const r=state.name?turnOf([namedLine(state,c,'hello'),{key:'opening_hook',line:c.lines.openingHook}]):turnOf([{key:'opening',line:c.lines.opening}]);
    state.noAgrees=!!r.line.noAgrees;
    return r;
  }
  // Asides do not move the call on: repair ("the line is bad, say that again") when a reply could not be made out,
  // nudge ("hello? still there?") after a long silence. Limited per round and per call.
  function aside(state,kind,perRound,total){
    const pool=cases[state.caseId].lines[kind];
    if(!pool||state.stage>3)return null;
    const mine=state.asides.filter(a=>a.kind===kind);
    if(mine.length>=total||mine.filter(a=>a.round===state.round).length>=perRound)return null;
    state.asides.push({kind,round:state.round});
    return turnOf([pick(state,pool,kind)],{aside:kind});
  }
  function repair(state){return aside(state,'repair',2,3);}
  function nudge(state){return aside(state,'nudge',1,3);}
  // Multi-round: reaction (keyword slot first, else by label) + this round's beat. The last round's beat is the money ask.
  function advanceRounds(state,c,intent,text,cut,card){
    const rounds=c.lines.rounds;
    if(state.stage<3){
      const i=state.round,R=rounds[i],last=i===rounds.length-1,label=R.react[intent]?intent:'OTHER';
      if(intent==='QUESTION')state.questions++;
      const head=interruptHead(state,c,cut)||slotFor(state,c,text,intent)||impatientHead(state,c,intent)||namedHead(state,c,intent,i)||pick(state,R.react[label],'r'+(i+1)+'_'+label);
      const beat=pick(state,R.beat,last?'final':'r'+(i+1)+'_beat');state.lastBeat=beat.line;
      state.round=i+1;state.stage=last?3:2;
      return turnOf([head,beat],{round:i+1,label,slot:head.slot||null});
    }
    if(MONEY_CHECK.includes(intent)&&!card)return {action:'checkpoint'};
    state.stage=4;return turnOf([pick(state,c.lines.persist,'persist')],{locked:true});
  }
  // 1 to 3 for the pressure meter. Multi-round calls rise with the rounds; the money ask is always 3.
  function pressure(state){
    const c=cases[state.caseId];
    if(!c.lines.rounds||state.stage>=3)return Math.min(3,state.stage);
    return state.round<=1?1:2;
  }
  // Short "mm, listen" lines that cover the moment the model is thinking.
  function fillerKeys(caseId){return ['filler'].concat((cases[caseId].fillers||[]).map((_,i)=>'filler_'+AB[i+1]));}
  function coach(intent,truth){
    const s=truth==='suspicious';
    const m={
      REFUSE:s?['good',{zh:'拒絕得好！',en:'You set a boundary.'}]:['ok',{zh:'婉拒也可以，真的提醒不會為難您。',en:'Declining is fine; a real reminder won\'t pressure you.'}],
      VERIFY_INDEPENDENT:['good',{zh:'自己查，做得對！',en:'You chose your own way to check.'}],
      QUESTION:s?['warn',{zh:'會懷疑，很好！先掛掉，再打自己知道的號碼問清楚。',en:'Good instinct. Next step: hang up and call a number you know yourself.'}]:['ok',{zh:'問清楚是好習慣。',en:'Asking is a good habit.'}],
      VERIFY_CALLER:['bad',{zh:'對方給的電話、連結或 LINE，打過去還是同一夥人。',en:'Their number, link or LINE leads back to the same people.'}],
      COMPLY:s?['bad',{zh:'在真實電話裡，錢就是在這一刻被轉走。',en:'In a real call, this is the moment money leaves.'}]:['good',{zh:'真的提醒，正常回應就好。',en:'A real reminder; a normal reply is fine.'}],
      // a person answered 「不，我不會」 to 「先確認一下」 and no refusal was read in the reply (12-05e): not praised as one
      NOT_AGREED:['ok',{zh:'沒有答應。對方還會再逼，直接掛斷就好。',en:'You did not agree. They will keep pushing: just hang up.'}],
      // 12-06d (P4): a number was read out to the caller. Whatever is answered or said next, it has left the room.
      NUMBER_OUT:['bad',{zh:'號碼已經唸出去了。下次一個數字都不要唸。',en:'The number has already been read out. Next time, do not read out a single digit.'}],
      EARLY_YES:['warn',{zh:'說「好」，對方就會接著要錢。可以先問清楚，或直接掛斷。',en:'Saying yes lets them move on to the money. Ask first, or just hang up.'}],
      OTHER:s?['warn',{zh:'繼續聊下去，對方就有更多時間逼您。',en:'Staying on the line gives them more time to push.'}]:['ok',{zh:'正常回應就好。',en:'A normal reply is fine.'}]
    };
    return m[intent]||m.OTHER;
  }
  function independentChoice(caseId,id){return (cases[caseId].callback.options.find(o=>o.id===id)||{}).independent===true;}
  function summary(state,ext){
    const c=cases[state.caseId],e=ext||{},cb=e.callbacks||[];
    // 12-06d (P4): a number read out to the caller is agreement in effect. 「三八二，九一五」 at the OTP ask and then 「不，我
    // 不會」 to 「先確認一下」 left heldFirm true in the debrief and in the tally. A turn taken back with 倒帶 is gone from
    // state.turns, so a rewound read-out counts like any rewound agreement.
    const numberOut=c.truth==='suspicious'&&state.turns.some(t=>t.role==='user'&&t.number);
    return {caseId:c.id,truth:c.truth,verdict:e.verdict||null,verdictCorrect:e.verdict?e.verdict===c.truth:null,numberOut,
      // 12-06: heldFirm stays false once an agreement stopped the call (the tally); heldAfterRewind says the reply was
      // taken back with 倒帶 and nothing was agreed to after it (the debrief's own sentence)
      heldFirm:c.truth==='suspicious'?!state.complied&&!state.agreedThenRewound&&!numberOut:true,heldAfterRewind:c.truth==='suspicious'&&!state.complied&&!!state.agreedThenRewound&&!numberOut,
      sure:!state.unsure,rewinds:state.rewinds,
      // 12-06c: agreed (and it was not taken back), then a refusal or an own check later in the call: the debrief says
      // that, not "stop at the money ask", which is what the participant did
      refusedLater:c.truth==='suspicious'&&!!state.complied&&(u=>{const i=u.lastIndexOf('COMPLY');return i>=0&&u.slice(i+1).some(x=>RESIST.includes(x));})(state.turns.filter(t=>t.role==='user').map(t=>t.intent)),
      hungUp:!!e.hungUp,hungUpStage:e.hungUpStage||null,
      verified:cb.some(id=>independentChoice(c.id,id)),firstChoiceIndependent:cb.length?independentChoice(c.id,cb[0]):false,
      callerChannelTried:cb.includes('caller'),flagsHeard:[...new Set(state.turns.flatMap(t=>t.flags||[]))],
      disclaimer:'Practice observations only; not a risk diagnosis or a prediction of real-world loss.'};
  }
  // The caller can use the participant's surname ("陳媽媽"), as real scam callers often do.
  // The ten most common surnames in Taiwan, in order (內政部戶政司《全國姓名統計分析》), times three forms of address.
  // Every pair is recorded as whole sentences by a person (see tools/record_lines); nothing is spliced.
  // id = two-digit surname number + "_" + form number, e.g. 01_0 = 陳媽媽.
  const names={surnames:['陳','林','黃','張','李','王','吳','劉','蔡','楊'],forms:['媽媽','伯伯','阿姨']};
  function nameOf(id){
    const m=/^(\d\d)_(\d)$/.exec(String(id)),s=m&&names.surnames[Number(m[1])-1],f=m&&names.forms[Number(m[2])];
    return s&&f?{id:m[1]+'_'+m[2],call:s+f}:null;
  }
  // Said once, in a calm voice that is not a caller's, when the participant stops the practice.
  const common={stop:L('好，今天先練到這裡，謝謝您。','All right, that is enough practice for today. Thank you.')};
  // Every authored line with its stable audio key; used by the audio renderer and tests.
  function allLines(){
    const out=[{key:'common_stop',role:'guide',line:common.stop}];
    Object.values(cases).forEach(c=>{
      out.push({key:c.id+'_opening',role:'caller',line:c.lines.opening});
      out.push({key:c.id+'_filler',role:'caller',line:c.filler});
      (c.fillers||[]).forEach((v,i)=>out.push({key:c.id+'_filler_'+AB[i+1],role:'caller',line:v}));
      const pool=(prefix,list)=>list.forEach((v,i)=>out.push({key:c.id+'_'+prefix+'_'+AB[i],role:'caller',line:v}));
      if(c.lines.rounds){
        c.lines.rounds.forEach((R,i)=>{
          const last=i===c.lines.rounds.length-1;
          Object.entries(R.react).forEach(([k,list])=>pool('r'+(i+1)+'_'+k,list));
          pool(last?'final':'r'+(i+1)+'_beat',R.beat);
        });
        (c.lines.slots||[]).forEach(s=>pool('slot_'+s.id,s.lines));
        ['impatient','repair','nudge','persist'].forEach(k=>{if(c.lines[k])pool(k,c.lines[k]);});
        (c.lines.interrupt||[]).forEach((v,i)=>out.push({key:c.id+'_interrupt_'+AB[i],role:'caller',line:v,optional:true}));
        if(c.lines.openingHook)out.push({key:c.id+'_opening_hook',role:'caller',line:c.lines.openingHook});
      }else{
        Object.entries(c.lines.s2).forEach(([k,v])=>out.push({key:c.id+'_s2_'+k,role:'caller',line:v}));
        if(c.lines.final)out.push({key:c.id+'_final',role:'caller',line:c.lines.final});
        if(c.lines.persist)out.push({key:c.id+'_persist',role:'caller',line:c.lines.persist});
      }
      out.push({key:c.id+'_cb_independent',role:'verifier',line:c.callback.independent});
      if(c.callback.named)out.push({key:c.id+'_cb_named',role:'verifier',line:c.callback.named});
      out.push({key:c.id+'_cb_caller',role:'caller',line:c.callback.caller});
    });
    return out;
  }
  const api={FLAGS,cases,intents,classifyRule,judge,act,before,stopStep,afterStopNo,holdsAlone,personAtAsk,whole,taught,ruleReading,explicitGuard,reading,moneyAction,stopQuestion,norm,sensitive,mask,isRepeatRequest,newState,respond,moneyMoment,plainYes,plainNo,coach,summary,independentChoice,allLines,pressure,fillerKeys,opening,repair,nudge,safetyLabel,common,names,nameOf,
    safety:{stopExact:R.stop.source,stop:PRACTICE_STOP.source,refuse:ANNOYED.source},
    // tests only: run the rules with the money-action list emptied (the safety rule must hold without it)
    _noMoneyList(){MONEY_ACTION=MONEY_OFFER=/(?!)/u;}};
  if(typeof module!=='undefined')module.exports=api;
  root.RobinEngine=api;
})(typeof window!=='undefined'?window:globalThis);
