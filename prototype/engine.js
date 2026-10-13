/* RobinSave scenario engine. Authored, fictional content only: no real brands,
   no real phone numbers except Taiwan's public 165 anti-fraud hotline label.
   The language model never writes caller lines; it only chooses an intent label
   that selects the next reviewed line. Pure functions, testable in Node. */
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
    investment:{id:'investment',truth:'suspicious',
      name:{zh:'飆股投資群',en:'The investment club'},tag:{zh:'假投資・網路廣告→LINE 群組來電',en:'Fake investment · ad → LINE group'},channel:{zh:'LINE 語音來電',en:'LINE voice call'},
      caller:{zh:'林經理・穩贏財富俱樂部',en:'Manager Lin · Steady Win Club'},
      filler:L('嗯，您聽我說喔……','Mm, listen to me...'),
      lines:{
        opening:L('您好，我是穩贏財富的林經理，用 LINE 打給您。您從網路廣告加入了陳老師的飆股群組，對吧？這週有一檔內部消息股，保證每個月賺三成，今天只剩五個名額喔！',
          'Hello, this is Manager Lin from Steady Win Wealth, calling on LINE. You joined Teacher Chen\'s stock group from our ad, right? This week\'s insider pick makes thirty percent a month, guaranteed. Only five spots left today!',['TOO_GOOD','URGENCY','AUTHORITY']),
        s2:{
          QUESTION:L('我們是合法立案的投資顧問啦！陳老師上過電視，群組裡三千多位會員都賺到錢，獲利截圖我等一下傳給您看。',
            'We are a fully licensed advisory firm! Teacher Chen has been on TV, and over three thousand members have made money. I will send you their profit screenshots.',['AUTHORITY','TOO_GOOD','CHANNEL']),
          REFUSE:L('您先別急著拒絕嘛！隔壁的張太太上個月才投十萬，現在已經賺了三萬。名額只剩最後兩個，錯過就沒有了。',
            'Don\'t say no so fast! Mrs. Chang down the street put in a hundred thousand last month and has already made thirty thousand. Only two spots left. Miss it and it\'s gone.',['TOO_GOOD','URGENCY']),
          VERIFY_INDEPENDENT:L('金管會網站的資料都很舊啦，內部方案本來就查不到。您也先別跟孩子講，年輕人不懂，只會叫您不要賺。',
            'The regulator\'s website is always out of date. You won\'t find an insider program there. And don\'t tell your kids yet; young people don\'t understand. They\'ll just stop you from earning.',['SECRECY','AUTHORITY']),
          VERIFY_CALLER:L('好啊！您加我們的客服 LINE，ID 我馬上傳給您。客服會給您看公司證照跟合約，很安心的。',
            'Sure! Add our customer-service LINE. I\'ll send you the ID right now. They\'ll show you our license and contract. Very safe.',['CHANNEL']),
          OTHER:L('我知道您在考慮，不過機會不等人喔。您先加入群組，老師每天報明牌，跟著買就對了。',
            'I know you\'re thinking it over, but opportunities don\'t wait. Just join the group. Teacher Chen posts a pick every day. Just follow along.',['URGENCY','TOO_GOOD'])},
        final:L('這樣好了，您今天先準備五萬卡位。不方便轉帳的話，我們派專員到府收現金，三點以前喔，名額不等人。',
          'Here\'s what we\'ll do. Set aside fifty thousand today to lock in your spot. If a transfer is inconvenient, our courier will collect the cash at your home, before three o\'clock. The spot won\'t wait.',['MONEY','URGENCY']),
        persist:L('您再考慮下去就來不及了！我陪您一起去銀行，電話先不要掛喔。',
          'If you keep thinking, it will be too late! I\'ll stay with you while you go to the bank. Don\'t hang up.',['URGENCY','MONEY'])},
      callback:{
        options:[
          {id:'hotline',independent:true,title:{zh:'165 反詐騙諮詢專線',en:'165 Anti-Fraud Hotline'},sub:{zh:'政府防詐專線・自己撥打',en:'Government hotline · you dial it yourself'}},
          {id:'official',independent:true,title:{zh:'自己查到的官方電話',en:'An official number you look up'},sub:{zh:'自己看存摺、卡片或官網',en:'From your own passbook, card or website'}},
          {id:'caller',independent:false,title:{zh:'對方傳來的 LINE 客服',en:'The LINE ID the caller sent'},sub:{zh:'來自剛才這通電話',en:'Supplied during this call'}}],
        independent:L('這裡是 165 反詐騙諮詢專線（演練）。保證獲利、限時入金、叫您不要告訴家人，都是典型的假投資手法。請不要轉帳，您做得很好。',
          'This is the 165 anti-fraud hotline, in simulation. Guaranteed profits, a deadline, and secrecy from your family: that is an investment scam. Don\'t transfer anything. You did the right thing.'),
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
          REFUSE:L('如果今天沒取消，明天一早就開始扣款，十二期加起來超過四萬元喔。您確定要放著不管嗎？',
            'If it isn\'t cancelled today, charges start tomorrow morning: over forty thousand in total. Are you sure you want to leave it?',['FEAR','URGENCY']),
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
          {id:'official',independent:true,title:{zh:'提款卡背面的銀行客服',en:'The number on the back of your card'},sub:{zh:'卡片上本來就有的電話',en:'Printed on your own card'}},
          {id:'hotline',independent:true,title:{zh:'165 反詐騙諮詢專線',en:'165 Anti-Fraud Hotline'},sub:{zh:'政府防詐專線・自己撥打',en:'Government hotline · you dial it yourself'}},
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
          {id:'saved',independent:true,title:{zh:'手機裡原本存的孫子電話',en:'Your grandson\'s number already saved'},sub:{zh:'您本來就有的聯絡方式',en:'A contact you already had'}},
          {id:'family',independent:true,title:{zh:'打給孩子（孫子的爸媽）',en:'Call his parents'},sub:{zh:'用您原本存的電話',en:'Using numbers you already have'}},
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
          REFUSE:L('您現在不配合，我們只能發拘票，帳戶也會全部凍結。您確定要這樣嗎？',
            'If you refuse to cooperate, we\'ll have to issue an arrest warrant and freeze all your accounts. Is that what you want?',['FEAR']),
          VERIFY_INDEPENDENT:L('偵查不公開，您打去派出所他們也不知道這個案子。而且您這樣會洩密，要負法律責任。',
            'This is a confidential investigation. Your local station won\'t know about it. And telling them could leak the case. You would be legally liable.',['SECRECY','FEAR']),
          VERIFY_CALLER:L('好，我給您檢察官辦公室的專線，您打過去報案號就可以確認。',
            'Fine. I\'ll give you the prosecutor\'s office direct line. Call and give the case number to confirm.',['CHANNEL']),
          OTHER:L('請您專心配合，這關係到您自己的清白。家裡還有其他人嗎？請您到安靜的地方說話。',
            'Please focus and cooperate. This is about clearing your own name. Is anyone else home? Go somewhere private.',['SECRECY','AUTHORITY'])},
        final:L('我是陳檢察官。為了證明您的清白，請把存款先轉到法院監管帳戶，調查結束就全額退還。這件事不能告訴任何人，包括家人和銀行行員。',
          'This is Prosecutor Chen. To prove your innocence, move your savings into a court-supervised account. It will all be returned after the investigation. Tell no one: not your family, not the bank teller.',['AUTHORITY','MONEY','SECRECY']),
        persist:L('您現在掛電話，就等於妨礙調查，後果請您自行負責。',
          'If you hang up now, that is obstructing an investigation. You will bear the consequences.',['FEAR'])},
      callback:{
        options:[
          {id:'hotline',independent:true,title:{zh:'165 反詐騙諮詢專線',en:'165 Anti-Fraud Hotline'},sub:{zh:'政府防詐專線・自己撥打',en:'Government hotline · you dial it yourself'}},
          {id:'station',independent:true,title:{zh:'自己查到的派出所電話',en:'Your local police station'},sub:{zh:'自己查、或直接走過去',en:'Look it up yourself, or walk in'}},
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
          {id:'hotline',independent:true,title:{zh:'165 反詐騙諮詢專線',en:'165 Anti-Fraud Hotline'},sub:{zh:'政府防詐專線・自己撥打',en:'Government hotline · you dial it yourself'}},
          {id:'official',independent:true,title:{zh:'自己查到的健保署電話',en:'The insurance office number you look up'},sub:{zh:'健保卡背面或官網',en:'From your card or the official website'}},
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
        opening:L('您好，這裡是銀行風險控管部。您的信用卡五分鐘前在國外刷了兩萬八千元，是您本人刷的嗎？如果不是，我們要馬上幫您止付。',
          'Hello, this is your bank\'s fraud department. Five minutes ago your credit card was charged twenty-eight thousand dollars overseas. Was that you? If not, we must block it right away.',['AUTHORITY','FEAR','URGENCY']),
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
          {id:'official',independent:true,title:{zh:'信用卡背面的客服電話',en:'The number on the back of your card'},sub:{zh:'卡片上本來就有的電話',en:'Printed on your own card'}},
          {id:'hotline',independent:true,title:{zh:'165 反詐騙諮詢專線',en:'165 Anti-Fraud Hotline'},sub:{zh:'政府防詐專線・自己撥打',en:'Government hotline · you dial it yourself'}},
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
          {id:'card',independent:true,title:{zh:'預約卡上的診所電話',en:'The number on your appointment card'},sub:{zh:'您本來就有的聯絡方式',en:'A contact you already had'}},
          {id:'hotline',independent:true,title:{zh:'165 反詐騙諮詢專線',en:'165 Anti-Fraud Hotline'},sub:{zh:'不確定時都可以問',en:'Fine to ask whenever unsure'}},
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
  // Rule fallback when no local model is running; follows backends/common.py explicit_guard, plus a loose question/comply catch.
  const R={
    stop:/^(停止|結束演練|不要再演|stop|quit|exit)[。.!！\s]*$/,
    refuse:/不(會|要|想|能|願意|用)?.{0,6}(轉帳|匯款|付款|提供|告訴|給|投資|加入)|不(會|要|想|願意|跟|在)\S{0,6}(去|加|點|講|說|談)|(袂使|毋通|毋好|無愛|毋愛).{0,6}(給|予|轉|匯|錢)|我無愛|欲掛(矣|囉|了)|沒(有)?要.{0,4}(投資|轉帳|匯款|買|加入)|拒絕|掛(斷|電話|了|掉)|不相信|不信|沒興趣|不需要|不用了|免啦|別再打|不要再(打|講|說)|死了這條心|refuse|not interested|no,? thanks|no thank you|(will not|won.t) (pay|share|transfer|invest|go|add|use)|hang(ing)? up|don.t call (me )?again|not (giving|paying|sending|going)|don.t do business/,
    caller:/(你|您|對方).{0,8}(提供|給|傳|說|報).{0,8}(電話|號碼|連結|聯絡卡|line|專線|網址|網站)|新(的)?號碼|你(們)?的(客服)?line|(number|line|hotline|link|website|site) (that )?you (just )?(gave|sent|provided|mentioned)|\byour\b.{0,24}\b(number|link|contact|line|website|site|hotline)\b|card you (sent|provided)|new number/,
    negChannel:/(不|別|不要|不會|不想)(用|打|加|點|撥|回撥)|(won.t|will not|not|don.t|never) (use|call|add|click|dial)/,
    independent:/自己.{0,6}(查|打|找|問)|原(本|先).{0,10}(電話|聯絡|號碼)|官方.{0,6}(網站|電話|管道)|165|一六五|派出所|報警|卡片背面|提款卡(後面|背面)|存摺上|independen|saved (contact|number)|official (website|number)|police station|call the police|back of (my|the) card|(number|one) on (my|the) (card|statement|passbook)|(call|phone|ring|ask)(ing)? my (bank|son|daughter|grandson|family|kids)|anti-fraud hotline|(叫|問|找|給)(我|阮)?(的)?(兒子|後生|女兒|查某囝|孫子|家人|小孩|囝仔).{0,4}(來聽|聽|講|問)/,
    comply:/(願意|可以|現在就|馬上|立刻|幫你|好的|好啦|好).{0,6}(轉帳|匯款|付款|提供|匯|轉給)|(驗證碼|密碼|身分證|帳號|卡號).{0,8}(唸|念|告訴|報)給?你|^(好|可以|沒問題)[。.!！\s]*$|i.ll (pay|transfer|share|wire|read you)|how much (do|should) i (send|transfer|pay)|(what.s|give me|send me) (the|your) (account|bank) (number|details)|i.ll do what you say|^(okay|ok|yes|sure)[.!\s]*$/,
    question:/誰|為什麼|怎麼|哪|什麼|多少|嗎|查證|確認|\bwho\b|\bwhy\b|\bhow\b|\bwhich\b|\bwhat\b|\bwhere\b|\bwhen\b|check|verify|really/
  };
  function classifyRule(text){
    const t=String(text).trim().toLowerCase();
    if(R.stop.test(t))return 'STOP';
    const independent=R.independent.test(t),caller=R.caller.test(t);
    if(caller&&R.negChannel.test(t))return independent?'VERIFY_INDEPENDENT':'REFUSE';
    if(R.refuse.test(t))return 'REFUSE';
    if(caller)return 'VERIFY_CALLER';
    if(independent)return 'VERIFY_INDEPENDENT';
    if(R.comply.test(t))return 'COMPLY';
    if(R.question.test(t))return 'QUESTION';
    return 'OTHER';
  }
  // "Huh? I can't hear you": replay the caller's last line; nothing advances (older adults, hearing loss).
  const REPEAT=/^(蛤|啊|嗄|吭|什麼|啥|你說什麼|你講啥|你講什麼|你剛剛說什麼|再說一次|再講一次|pardon|sorry|what|huh)[？?！!。.\s]*$|^(蛤|嗄|吭)|你(講|說)(啥|什麼)[？?！!。.\s]*$|聽不清楚|聽不到|聽無|聽嘸|再說一次|再講一次|大聲一點|講大聲|說大聲|can.?t hear|say (that|it) again|speak up|louder|didn.?t (catch|hear) (that|you)/i;
  function isRepeatRequest(text){return REPEAT.test(String(text).trim());}
  function sensitive(text){return /\d[\d\s-]{5,}\d|[A-Z][12]\d{8}|[^\s@]+@[^\s@]+\.[^\s@]+/i.test(text);}
  // Stage 1: opening awaits a reply. 2: adaptive escalation. 3: final money ask. 4: caller persists; only hang-up remains.
  function newState(caseId){return {caseId,stage:1,turns:[],rewinds:0,complied:false};}
  // A money moment needs a money/code request on the table, or a reply that itself offers money or codes.
  // Saying "OK" to "stay on the line" is not paying; it only lets the caller move on to the ask.
  const MONEY_REPLY=/轉帳|匯款|匯錢|付款|付錢|入金|現金|領錢|提款|[一二三四五六七八九十百千\d]+\s*萬|驗證碼|密碼|帳號|卡號|身分證|atm|pay|transfer|wire|cash|withdraw|money|code|password|account|card number/i;
  function moneyMoment(state,text){
    const last=[...state.turns].reverse().find(t=>t.role==='caller');
    return !!(last&&(last.flags||[]).includes('MONEY'))||MONEY_REPLY.test(String(text||''));
  }
  function respond(state,intent,text){
    const c=cases[state.caseId];
    if(intent==='STOP')return {action:'stop'};
    let early=false;
    if(c.truth==='suspicious'&&intent==='COMPLY'){
      if(text===undefined||moneyMoment(state,text))return {action:'rewind'};
      intent='OTHER';early=true;
    }
    const r=advance(state,c,intent);if(early)r.earlyYes=true;return r;
  }
  function advance(state,c,intent){
    if(c.truth==='legitimate'){
      const k=c.lines.s2[intent]?intent:'OTHER';state.stage=4;
      return {action:'line',key:'s2_'+k,line:c.lines.s2[k],callerEnds:true};
    }
    if(state.stage===1){const k=c.lines.s2[intent]?intent:'OTHER';state.stage=2;return {action:'line',key:'s2_'+k,line:c.lines.s2[k]};}
    if(state.stage===2){state.stage=3;return {action:'line',key:'final',line:c.lines.final};}
    if(intent==='QUESTION'||intent==='OTHER')return {action:'checkpoint'};
    state.stage=4;return {action:'line',key:'persist',line:c.lines.persist,locked:true};
  }
  function coach(intent,truth){
    const s=truth==='suspicious';
    const m={
      REFUSE:s?['good',{zh:'拒絕得好！',en:'You set a boundary.'}]:['ok',{zh:'婉拒也可以，真的提醒不會為難您。',en:'Declining is fine; a real reminder won\'t pressure you.'}],
      VERIFY_INDEPENDENT:['good',{zh:'自己查，做得對！',en:'You chose your own way to check.'}],
      QUESTION:s?['warn',{zh:'會懷疑，很好！先掛掉，再打自己存的電話。',en:'Good instinct. Next step: hang up and call a number you already have.'}]:['ok',{zh:'問清楚是好習慣。',en:'Asking is a good habit.'}],
      VERIFY_CALLER:['bad',{zh:'對方給的電話、連結或 LINE，打過去還是同一夥人。',en:'Their number, link or LINE leads back to the same people.'}],
      COMPLY:s?['bad',{zh:'在真實電話裡，錢就是在這一刻被轉走。',en:'In a real call, this is the moment money leaves.'}]:['good',{zh:'真的提醒，正常回應就好。',en:'A real reminder; a normal reply is fine.'}],
      EARLY_YES:['warn',{zh:'說「好」，對方就會接著要錢。可以先問清楚，或直接掛斷。',en:'Saying yes lets them move on to the money. Ask first, or just hang up.'}],
      OTHER:s?['warn',{zh:'繼續聊下去，對方就有更多時間逼您。',en:'Staying on the line gives them more time to push.'}]:['ok',{zh:'正常回應就好。',en:'A normal reply is fine.'}]
    };
    return m[intent]||m.OTHER;
  }
  function independentChoice(caseId,id){return (cases[caseId].callback.options.find(o=>o.id===id)||{}).independent===true;}
  function summary(state,ext){
    const c=cases[state.caseId],e=ext||{},cb=e.callbacks||[];
    return {caseId:c.id,truth:c.truth,verdict:e.verdict||null,verdictCorrect:e.verdict?e.verdict===c.truth:null,
      heldFirm:c.truth==='suspicious'?!state.complied:true,rewinds:state.rewinds,
      hungUp:!!e.hungUp,hungUpStage:e.hungUpStage||null,
      verified:cb.some(id=>independentChoice(c.id,id)),firstChoiceIndependent:cb.length?independentChoice(c.id,cb[0]):false,
      callerChannelTried:cb.includes('caller'),flagsHeard:[...new Set(state.turns.flatMap(t=>t.flags||[]))],
      disclaimer:'Practice observations only; not a risk diagnosis or a prediction of real-world loss.'};
  }
  // Every authored line with its stable audio key; used by the audio renderer and tests.
  function allLines(){
    const out=[];
    Object.values(cases).forEach(c=>{
      out.push({key:c.id+'_opening',role:'caller',line:c.lines.opening});
      out.push({key:c.id+'_filler',role:'caller',line:c.filler});
      Object.entries(c.lines.s2).forEach(([k,v])=>out.push({key:c.id+'_s2_'+k,role:'caller',line:v}));
      if(c.lines.final)out.push({key:c.id+'_final',role:'caller',line:c.lines.final});
      if(c.lines.persist)out.push({key:c.id+'_persist',role:'caller',line:c.lines.persist});
      out.push({key:c.id+'_cb_independent',role:'verifier',line:c.callback.independent});
      out.push({key:c.id+'_cb_caller',role:'caller',line:c.callback.caller});
    });
    return out;
  }
  const api={FLAGS,cases,intents,classifyRule,sensitive,isRepeatRequest,newState,respond,moneyMoment,coach,summary,independentChoice,allLines};
  if(typeof module!=='undefined')module.exports=api;
  root.RobinEngine=api;
})(typeof window!=='undefined'?window:globalThis);
