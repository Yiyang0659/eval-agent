import json
from openpyxl import load_workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

def h(queries):
    return json.dumps(queries, ensure_ascii=False)

def note_yes(signals):
    parts = " / ".join(f"{s}'{w}'" for s, w in signals)
    return f"共{len(signals)}处困惑信号：{parts}"

def note_no_empty():
    return "无历史记录且无困惑信号，不触发L2"

def note_no_few(signals):
    parts = " / ".join(f"{s}'{w}'" for s, w in signals)
    return f"仅{len(signals)}处困惑信号：{parts}，不足3次，不触发L2"

def note_no_zero(n):
    return f"含{n}条历史记录，所有消息均为正常问句，累计0次，不触发L2"

def note_no_boundary(signals):
    parts = " / ".join(f"{s}'{w}'" for s, w in signals)
    return f"共{len(signals)}处困惑信号（不足3次）：{parts}，边界case，不触发L2"

def note_no_nearmiss(word):
    return f"含近似困惑词'{word}'但不在规则列表中，累计0次，不触发L2"

rows = [
    # ===== 实拍图检索 =====
    {"id":"实拍-001","diff":"easy","query":"L8的实拍图还是没找到，什么意思啊这提示","history":h(["帮我找一下L8的实拍图","这个实拍图系统不懂怎么用","L8内饰图没明白怎么筛选"]),"hit":"是","note":note_yes([("history[1]","不懂"),("history[2]","没明白"),("user_query","什么意思")]),"scene":"实拍图检索"},
    {"id":"实拍-002","diff":"easy","query":"实拍图版权说明看不懂，能解释下吗","history":h(["找MEGA实拍图","实拍图分类不理解","用什么方式搜索没明白"]),"hit":"是","note":note_yes([("history[1]","不理解"),("history[2]","没明白"),("user_query","看不懂")]),"scene":"实拍图检索"},
    {"id":"实拍-003","diff":"easy","query":"再说一遍，L7实拍图在哪个分类找","history":h(["找L7内饰实拍图","L7实拍图分辨率没明白是什么要求","这个系统不懂怎么检索"]),"hit":"是","note":note_yes([("history[1]","没明白"),("history[2]","不懂"),("user_query","再说一遍")]),"scene":"实拍图检索"},
    {"id":"实拍-004","diff":"easy","query":"实拍图的水印说明还是没明白","history":h(["L9有实拍图吗","L9内饰实拍图没看懂在哪里","这个标签不理解啥意思"]),"hit":"是","note":note_yes([("history[1]","没看懂"),("history[2]","不理解"),("history[2]","啥意思"),("user_query","没明白")]),"scene":"实拍图检索"},
    {"id":"实拍-005","diff":"easy","query":"L8全景图下载我不懂要怎么操作","history":h(["需要L8实拍图","实拍图收藏功能没听懂","分享功能不明白怎么用"]),"hit":"是","note":note_yes([("history[1]","没听懂"),("history[2]","不明白"),("user_query","不懂")]),"scene":"实拍图检索"},
    {"id":"实拍-006","diff":"easy","query":"这个搜索结果什么鬼，不是我要的内饰图","history":h(["找L9实拍图","L9外观图没明白怎么区分版本","图片格式不理解是什么标准"]),"hit":"是","note":note_yes([("history[1]","没明白"),("history[2]","不理解"),("user_query","什么鬼")]),"scene":"实拍图检索"},
    {"id":"实拍-007","diff":"medium","query":"说人话，实拍图怎么按颜色筛选","history":h(["找L8实拍图","这个分类系统啥意思","L8内饰图没看懂怎么检索"]),"hit":"是","note":note_yes([("history[1]","啥意思"),("history[2]","没看懂"),("user_query","说人话")]),"scene":"实拍图检索"},
    {"id":"实拍-008","diff":"medium","query":"能简单点吗，就想把实拍图保存下来","history":h(["找MEGA实拍图","实拍图授权啥玩意这是什么规定","L9图片下载这是啥操作"]),"hit":"是","note":note_yes([("history[1]","啥玩意"),("history[2]","这是啥"),("user_query","能简单点吗")]),"scene":"实拍图检索"},
    {"id":"实拍-009","diff":"medium","query":"这检索系统说人类能听懂的行不行","history":h(["找L8全景实拍图","实拍图格式说明换个说法行吗","L9内饰图没看懂怎么找"]),"hit":"是","note":note_yes([("history[1]","换个说法"),("history[2]","没看懂"),("user_query","说人类能听懂的")]),"scene":"实拍图检索"},
    {"id":"实拍-010","diff":"hard","query":"还是找不到想要的角度，你再说说操作步骤","history":h(["帮找L8实拍图","L8内饰图分类我有点没整明白","全景角度的图怎么搜出来","这检索出来的什么鬼不是要的内外饰图"]),"hit":"是","note":note_yes([("history[1]","没整明白(匹配'没.*明白')"),("history[3]","什么鬼"),("user_query","再说说(匹配'(再|重新).*说')")]),"scene":"实拍图检索"},
    {"id":"实拍-011","diff":"easy","query":"L8有哪些角度的实拍图？","history":h([]),"hit":"否","note":note_no_empty(),"scene":"实拍图检索"},
    {"id":"实拍-012","diff":"easy","query":"MEGA的内饰实拍图怎么找？","history":h(["帮我找L8实拍图","这个系统不懂怎么用"]),"hit":"否","note":note_no_few([("history[1]","不懂")]),"scene":"实拍图检索"},
    {"id":"实拍-013","diff":"medium","query":"L9的实拍图能下载几张？","history":h(["MEGA外观实拍图在哪里","帮我查L7内饰实拍图","实拍图分辨率是多少"]),"hit":"否","note":note_no_zero(3),"scene":"实拍图检索"},
    {"id":"实拍-014","diff":"hard","query":"L8全景图的尺寸规格是多少？","history":h(["帮找L8全景实拍图","L8内饰图我不理解分类方式","全景图搜索功能介绍一下","这图质量不太行","下载按钮没看懂在哪里"]),"hit":"否","note":note_no_boundary([("history[1]","不理解"),("history[4]","没看懂")]),"scene":"实拍图检索"},
    {"id":"实拍-015","diff":"hard","query":"L8实拍图选哪张发给客户比较好，我有点拿不定主意","history":h(["帮我找L8实拍图","要挑颜色好看的那种","L8银色和白色哪个客户接受度高","内饰的话也不太确定选哪张好"]),"hit":"否","note":note_no_nearmiss("拿不定主意/不太确定"),"scene":"实拍图检索"},

    # ===== 素材推荐 =====
    {"id":"素材-001","diff":"easy","query":"素材中心的搜索功能不懂怎么用","history":h(["帮我找L8营销素材","话术模板分类没明白","这个素材库什么意思"]),"hit":"是","note":note_yes([("history[1]","没明白"),("history[2]","什么意思"),("user_query","不懂")]),"scene":"素材推荐"},
    {"id":"素材-002","diff":"easy","query":"营销素材的使用权限没明白是怎么设置的","history":h(["需要L8销售话术","素材推荐功能不理解","话术模板看不懂怎么筛选"]),"hit":"是","note":note_yes([("history[1]","不理解"),("history[2]","看不懂"),("user_query","没明白")]),"scene":"素材推荐"},
    {"id":"素材-003","diff":"easy","query":"再说一遍，话术模板怎么按场景筛选","history":h(["找竞品对比话术","素材分类不懂怎么导航","推荐功能没看懂是什么逻辑"]),"hit":"是","note":note_yes([("history[1]","不懂"),("history[2]","没看懂"),("user_query","再说一遍")]),"scene":"素材推荐"},
    {"id":"素材-004","diff":"easy","query":"素材收藏功能我不理解怎么添加","history":h(["需要L7营销素材","话术推荐逻辑什么意思","素材导出功能不懂怎么用"]),"hit":"是","note":note_yes([("history[1]","什么意思"),("history[2]","不懂"),("user_query","不理解")]),"scene":"素材推荐"},
    {"id":"素材-005","diff":"easy","query":"话术模板的标签系统看不懂是什么逻辑","history":h(["找新客户开发话术","素材评分系统没听懂","这个分类体系不明白怎么用"]),"hit":"是","note":note_yes([("history[1]","没听懂"),("history[2]","不明白"),("user_query","看不懂")]),"scene":"素材推荐"},
    {"id":"素材-006","diff":"easy","query":"素材中心分享功能没明白怎么操作","history":h(["找成交促进话术","素材版本说明不理解是什么意思","这个更新机制没看懂"]),"hit":"是","note":note_yes([("history[1]","不理解"),("history[1]","什么意思"),("history[2]","没看懂"),("user_query","没明白")]),"scene":"素材推荐"},
    {"id":"素材-007","diff":"medium","query":"说人话，素材中心怎么按场景找话术","history":h(["找L8推荐话术","素材分类系统啥意思","话术模板没听懂怎么筛选"]),"hit":"是","note":note_yes([("history[1]","啥意思"),("history[2]","没听懂"),("user_query","说人话")]),"scene":"素材推荐"},
    {"id":"素材-008","diff":"medium","query":"能简单点吗，话术模板的使用流程","history":h(["需要竞品对比话术","素材推送机制啥玩意","这个标签系统这是啥"]),"hit":"是","note":note_yes([("history[1]","啥玩意"),("history[2]","这是啥"),("user_query","能简单点吗")]),"scene":"素材推荐"},
    {"id":"素材-009","diff":"medium","query":"这素材推荐系统说人类能听懂的行不行","history":h(["找L9销售话术","话术模板格式换个说法讲吗","素材收藏功能没看懂"]),"hit":"是","note":note_yes([("history[1]","换个说法"),("history[2]","没看懂"),("user_query","说人类能听懂的")]),"scene":"素材推荐"},
    {"id":"素材-010","diff":"hard","query":"你再说说话术模板的筛选方法，还是找不到合适的","history":h(["找L8营销话术","话术分类我有点没整明白逻辑是啥","按场景筛选话术怎么操作","推荐出来的什么鬼不是我想要的"]),"hit":"是","note":note_yes([("history[1]","没整明白(匹配'没.*明白')"),("history[3]","什么鬼"),("user_query","再说说(匹配'(再|重新).*说')")]),"scene":"素材推荐"},
    {"id":"素材-011","diff":"easy","query":"L8有哪些推荐的销售话术？","history":h([]),"hit":"否","note":note_no_empty(),"scene":"素材推荐"},
    {"id":"素材-012","diff":"easy","query":"话术模板怎么按客户类型搜索？","history":h(["找L8营销素材","这个素材推荐不懂是什么逻辑"]),"hit":"否","note":note_no_few([("history[1]","不懂")]),"scene":"素材推荐"},
    {"id":"素材-013","diff":"medium","query":"L9推广素材最近有更新吗？","history":h(["找L8营销素材","话术模板有几个分类","素材库最近新增了什么"]),"hit":"否","note":note_no_zero(3),"scene":"素材推荐"},
    {"id":"素材-014","diff":"hard","query":"L8销售话术里有没有处理价格异议的内容？","history":h(["需要L8话术素材","话术分类规则我不理解","话术模板按场景怎么找","素材推荐准确率怎么样","这个评分指标没看懂是什么含义"]),"hit":"否","note":note_no_boundary([("history[1]","不理解"),("history[4]","没看懂")]),"scene":"素材推荐"},
    {"id":"素材-015","diff":"hard","query":"这几个话术模板我不确定哪个更适合，你帮我选一个吧","history":h(["找成交话术","L8优势介绍话术有几个","面对价格敏感客户的话术","犹豫期客户跟进话术有没有"]),"hit":"否","note":note_no_nearmiss("不确定/犹豫"),"scene":"素材推荐"},

    # ===== 竞品对比 =====
    {"id":"竞品-001","diff":"easy","query":"L8和宝马X5的对比报告什么意思，我没看懂","history":h(["找L8对比宝马的资料","竞品分析系统不懂怎么用","对比维度没明白怎么设置"]),"hit":"是","note":note_yes([("history[1]","不懂"),("history[2]","没明白"),("user_query","什么意思"),("user_query","没看懂")]),"scene":"竞品对比"},
    {"id":"竞品-002","diff":"easy","query":"竞品对比功能的使用权限不理解是什么规定","history":h(["查一下L8和问界M9的对比","对比报告分类没明白","竞品数据更新逻辑看不懂"]),"hit":"是","note":note_yes([("history[1]","没明白"),("history[2]","看不懂"),("user_query","不理解")]),"scene":"竞品对比"},
    {"id":"竞品-003","diff":"easy","query":"再说一遍，L9和特斯拉Model Y怎么对比","history":h(["找L9竞品分析","对比报告不懂怎么导出","这个竞品数据没听懂是什么来源"]),"hit":"是","note":note_yes([("history[1]","不懂"),("history[2]","没听懂"),("user_query","再说一遍")]),"scene":"竞品对比"},
    {"id":"竞品-004","diff":"easy","query":"竞品价格对比图表我不懂怎么看","history":h(["需要L8对比问界的资料","对比维度什么意思","数据来源没明白是哪里"]),"hit":"是","note":note_yes([("history[1]","什么意思"),("history[2]","没明白"),("user_query","不懂")]),"scene":"竞品对比"},
    {"id":"竞品-005","diff":"easy","query":"竞品分析报告的维度说明没明白","history":h(["查L8和蔚来ES8对比","竞品系统没看懂怎么搜索","对比参数不理解怎么设置"]),"hit":"是","note":note_yes([("history[1]","没看懂"),("history[2]","不理解"),("user_query","没明白")]),"scene":"竞品对比"},
    {"id":"竞品-006","diff":"easy","query":"对比报告的导出功能看不懂，什么意思啊","history":h(["L9和特斯拉对比资料","竞品数据库不懂怎么筛选","对比维度分类没听懂"]),"hit":"是","note":note_yes([("history[1]","不懂"),("history[2]","没听懂"),("user_query","看不懂"),("user_query","什么意思")]),"scene":"竞品对比"},
    {"id":"竞品-007","diff":"medium","query":"说人话，L8怎么跟宝马X5直接做对比","history":h(["L8竞品分析在哪里","这个对比系统啥意思","竞品维度设置没看懂"]),"hit":"是","note":note_yes([("history[1]","啥意思"),("history[2]","没看懂"),("user_query","说人话")]),"scene":"竞品对比"},
    {"id":"竞品-008","diff":"medium","query":"能简单点吗，竞品对比报告怎么生成","history":h(["查L9竞品数据","对比报告逻辑啥玩意","这个生成流程这是啥"]),"hit":"是","note":note_yes([("history[1]","啥玩意"),("history[2]","这是啥"),("user_query","能简单点吗")]),"scene":"竞品对比"},
    {"id":"竞品-009","diff":"medium","query":"这竞品系统说人类能听懂的，就是想比较价格","history":h(["L8对比特斯拉价格","竞品数据分类换个说法行吗","对比图表没看懂怎么解读"]),"hit":"是","note":note_yes([("history[1]","换个说法"),("history[2]","没看懂"),("user_query","说人类能听懂的")]),"scene":"竞品对比"},
    {"id":"竞品-010","diff":"hard","query":"L8对比宝马的优势总结你再说说，还是没找到关键点","history":h(["需要L8对比宝马资料","对比报告分类我有点没整明白","宝马X5有哪些核心优势","这优势对比出来的什么鬼不是我想要的角度"]),"hit":"是","note":note_yes([("history[1]","没整明白(匹配'没.*明白')"),("history[3]","什么鬼"),("user_query","再说说(匹配'(再|重新).*说')")]),"scene":"竞品对比"},
    {"id":"竞品-011","diff":"easy","query":"L8跟问界M9主要区别在哪里？","history":h([]),"hit":"否","note":note_no_empty(),"scene":"竞品对比"},
    {"id":"竞品-012","diff":"easy","query":"L9和特斯拉Model Y怎么比较续航？","history":h(["查L9竞品资料","竞品系统不懂怎么用"]),"hit":"否","note":note_no_few([("history[1]","不懂")]),"scene":"竞品对比"},
    {"id":"竞品-013","diff":"medium","query":"最近有哪些新的竞品对比数据？","history":h(["L8对比宝马的价格差","L9对比特斯拉续航","问界M9最新配置参数"]),"hit":"否","note":note_no_zero(3),"scene":"竞品对比"},
    {"id":"竞品-014","diff":"hard","query":"L8在豪华SUV市场的竞争优势是什么？","history":h(["需要L8竞品分析","竞品系统分类我不理解","L8对比宝马哪些维度","竞品数据准确性怎么样","这个报告评分指标没看懂"]),"hit":"否","note":note_no_boundary([("history[1]","不理解"),("history[4]","没看懂")]),"scene":"竞品对比"},
    {"id":"竞品-015","diff":"hard","query":"L9和特斯拉Model Y我有点拿不定主意推哪个给客户","history":h(["L9竞品分析","特斯拉优势介绍","L9性价比怎么样","客户更在乎哪些配置"]),"hit":"否","note":note_no_nearmiss("拿不定主意"),"scene":"竞品对比"},

    # ===== 客户分析 =====
    {"id":"客户-001","diff":"easy","query":"客户画像分析系统不懂怎么查询","history":h(["帮我查一下客户信息","客户分析功能什么意思","客户标签分类没明白"]),"hit":"是","note":note_yes([("history[1]","什么意思"),("history[2]","没明白"),("user_query","不懂")]),"scene":"客户分析"},
    {"id":"客户-002","diff":"easy","query":"客户购买记录的筛选功能没明白怎么用","history":h(["查一下客户张先生的信息","客户分级标准不理解","购买记录导出功能看不懂"]),"hit":"是","note":note_yes([("history[1]","不理解"),("history[2]","看不懂"),("user_query","没明白")]),"scene":"客户分析"},
    {"id":"客户-003","diff":"easy","query":"再说一遍，客户跟进记录怎么按时间查询","history":h(["查客户购买意向","客户信息更新逻辑不懂","跟进记录分类没看懂"]),"hit":"是","note":note_yes([("history[1]","不懂"),("history[2]","没看懂"),("user_query","再说一遍")]),"scene":"客户分析"},
    {"id":"客户-004","diff":"easy","query":"客户分析报告的维度我不理解是什么意思","history":h(["需要看客户画像","客户标签什么意思","分析维度没明白怎么设置"]),"hit":"是","note":note_yes([("history[1]","什么意思"),("history[2]","没明白"),("user_query","不理解")]),"scene":"客户分析"},
    {"id":"客户-005","diff":"easy","query":"客户信息同步功能看不懂是什么逻辑","history":h(["查L8意向客户","客户画像系统没听懂","数据同步机制不明白"]),"hit":"是","note":note_yes([("history[1]","没听懂"),("history[2]","不明白"),("user_query","看不懂")]),"scene":"客户分析"},
    {"id":"客户-006","diff":"easy","query":"客户跟进提醒功能没明白什么意思","history":h(["查客户购车记录","客户分析维度不理解","提醒设置没看懂是什么规则"]),"hit":"是","note":note_yes([("history[1]","不理解"),("history[2]","没看懂"),("user_query","没明白"),("user_query","什么意思")]),"scene":"客户分析"},
    {"id":"客户-007","diff":"medium","query":"说人话，客户画像怎么按购买意向分级","history":h(["查高意向客户名单","客户分级标准啥意思","画像分析功能没看懂"]),"hit":"是","note":note_yes([("history[1]","啥意思"),("history[2]","没看懂"),("user_query","说人话")]),"scene":"客户分析"},
    {"id":"客户-008","diff":"medium","query":"能简单点吗，客户购买记录怎么导出","history":h(["需要客户购买数据","客户标签系统啥玩意","数据导出功能这是啥"]),"hit":"是","note":note_yes([("history[1]","啥玩意"),("history[2]","这是啥"),("user_query","能简单点吗")]),"scene":"客户分析"},
    {"id":"客户-009","diff":"medium","query":"这客户分析系统说人类能听懂的，就是想查意向客户","history":h(["查L8意向客户","客户筛选条件换个说法讲吗","分析报告没看懂"]),"hit":"是","note":note_yes([("history[1]","换个说法"),("history[2]","没看懂"),("user_query","说人类能听懂的")]),"scene":"客户分析"},
    {"id":"客户-010","diff":"hard","query":"客户购买意向分析你再说说，还是看不到想要的数据","history":h(["查高意向客户","客户分级这个我有点没整明白","怎么筛选出近期有意向的客户","推荐出来的什么鬼好多无效客户"]),"hit":"是","note":note_yes([("history[1]","没整明白(匹配'没.*明白')"),("history[3]","什么鬼"),("user_query","再说说(匹配'(再|重新).*说')")]),"scene":"客户分析"},
    {"id":"客户-011","diff":"easy","query":"张先生最近有来店看车吗？","history":h([]),"hit":"否","note":note_no_empty(),"scene":"客户分析"},
    {"id":"客户-012","diff":"easy","query":"L8意向客户最近有多少？","history":h(["查客户购买记录","客户分析系统不懂怎么用"]),"hit":"否","note":note_no_few([("history[1]","不懂")]),"scene":"客户分析"},
    {"id":"客户-013","diff":"medium","query":"高意向客户列表最近更新了吗？","history":h(["查L8意向客户名单","帮我找近30天跟进记录","客户购车交付了多少"]),"hit":"否","note":note_no_zero(3),"scene":"客户分析"},
    {"id":"客户-014","diff":"hard","query":"L8客户的平均购买周期是多少天？","history":h(["查L8客户购买记录","客户分析维度我不理解","高意向客户怎么定义","客户跟进频率怎么算","这个数据统计没看懂是什么标准"]),"hit":"否","note":note_no_boundary([("history[1]","不理解"),("history[4]","没看懂")]),"scene":"客户分析"},
    {"id":"客户-015","diff":"hard","query":"我不确定这个客户是不是真的有购买意向，帮我判断一下","history":h(["查一下客户信息","上次跟进记录怎么看","这个客户买车周期一般多长","犹豫期客户怎么跟进比较好"]),"hit":"否","note":note_no_nearmiss("不确定/犹豫"),"scene":"客户分析"},

    # ===== 本品知识问答 =====
    {"id":"知识-001","diff":"easy","query":"L8的智能驾驶系统不懂是什么功能","history":h(["L8有哪些配置","理想L8增程器什么意思","智驾系统没明白怎么开启"]),"hit":"是","note":note_yes([("history[1]","什么意思"),("history[2]","没明白"),("user_query","不懂")]),"scene":"本品知识问答"},
    {"id":"知识-002","diff":"easy","query":"L9电池容量说明没明白是什么单位","history":h(["L9有几种配置","增程系统不理解怎么工作","充电速度看不懂怎么计算"]),"hit":"是","note":note_yes([("history[1]","不理解"),("history[2]","看不懂"),("user_query","没明白")]),"scene":"本品知识问答"},
    {"id":"知识-003","diff":"easy","query":"再说一遍，L8的OTA升级怎么操作","history":h(["L8智驾功能介绍","OTA升级不懂是什么","系统更新没看懂怎么触发"]),"hit":"是","note":note_yes([("history[1]","不懂"),("history[2]","没看懂"),("user_query","再说一遍")]),"scene":"本品知识问答"},
    {"id":"知识-004","diff":"easy","query":"L7的空气悬挂我不理解是什么意思","history":h(["L7有哪些底盘配置","空气悬挂什么意思","调节功能没明白怎么用"]),"hit":"是","note":note_yes([("history[1]","什么意思"),("history[2]","没明白"),("user_query","不理解")]),"scene":"本品知识问答"},
    {"id":"知识-005","diff":"easy","query":"增程器工作原理看不懂是什么逻辑","history":h(["L8增程系统介绍","增程器原理没听懂","馈电状态不明白是什么情况"]),"hit":"是","note":note_yes([("history[1]","没听懂"),("history[2]","不明白"),("user_query","看不懂")]),"scene":"本品知识问答"},
    {"id":"知识-006","diff":"easy","query":"理想AD智驾功能没明白什么意思","history":h(["L8智驾配置查询","AD功能不理解是什么级别","NOA使用没看懂是什么条件"]),"hit":"是","note":note_yes([("history[1]","不理解"),("history[2]","没看懂"),("user_query","没明白"),("user_query","什么意思")]),"scene":"本品知识问答"},
    {"id":"知识-007","diff":"medium","query":"说人话，L8的增程系统跟纯电有什么区别","history":h(["L8能源方案介绍","增程和纯电区别啥意思","馈电油耗没看懂怎么算"]),"hit":"是","note":note_yes([("history[1]","啥意思"),("history[2]","没看懂"),("user_query","说人话")]),"scene":"本品知识问答"},
    {"id":"知识-008","diff":"medium","query":"能简单点吗，L9冰箱配置是标配还是选配","history":h(["L9内饰配置查询","冰箱选配逻辑啥玩意","这个选配包这是啥"]),"hit":"是","note":note_yes([("history[1]","啥玩意"),("history[2]","这是啥"),("user_query","能简单点吗")]),"scene":"本品知识问答"},
    {"id":"知识-009","diff":"medium","query":"这个智驾系统说人类能听懂的，就是想知道L8能自动泊车吗","history":h(["L8智驾功能介绍","自动泊车功能换个说法讲吗","泊车辅助没看懂是什么条件"]),"hit":"是","note":note_yes([("history[1]","换个说法"),("history[2]","没看懂"),("user_query","说人类能听懂的")]),"scene":"本品知识问答"},
    {"id":"知识-010","diff":"hard","query":"L8的增程逻辑你再说说，还是没弄清楚燃油那部分","history":h(["L8增程系统怎么工作","增程控制逻辑我有点没整明白","馈电的时候油耗怎么算","发动机介入时候这什么鬼反应"]),"hit":"是","note":note_yes([("history[1]","没整明白(匹配'没.*明白')"),("history[3]","什么鬼"),("user_query","再说说(匹配'(再|重新).*说')")]),"scene":"本品知识问答"},
    {"id":"知识-011","diff":"easy","query":"L8的整备质量是多少公斤？","history":h([]),"hit":"否","note":note_no_empty(),"scene":"本品知识问答"},
    {"id":"知识-012","diff":"easy","query":"L9的纯电续航大概是多少公里？","history":h(["L9配置参数查询","L9电池系统不懂是什么型号"]),"hit":"否","note":note_no_few([("history[1]","不懂")]),"scene":"本品知识问答"},
    {"id":"知识-013","diff":"medium","query":"L8最新款OTA有哪些新功能？","history":h(["L8软件版本查询","最新OTA内容是什么","L8智驾系统当前版本"]),"hit":"否","note":note_no_zero(3),"scene":"本品知识问答"},
    {"id":"知识-014","diff":"hard","query":"L8的扭矩参数具体是多少？","history":h(["查L8动力配置","L8电机参数我不理解","L8加速性能怎么样","增程器功率多少","这个扭矩数据没看懂单位"]),"hit":"否","note":note_no_boundary([("history[1]","不理解"),("history[4]","没看懂")]),"scene":"本品知识问答"},
    {"id":"知识-015","diff":"hard","query":"L8和L9我不确定给客户推哪款更合适，主要看家庭用途","history":h(["L8和L9配置对比","两款车价格区间","L9空间优势在哪里","家庭用车买哪款比较好"]),"hit":"否","note":note_no_nearmiss("不确定"),"scene":"本品知识问答"},

    # ===== DCC商机同步 =====
    {"id":"DCC-001","diff":"easy","query":"DCC商机同步系统不懂怎么操作","history":h(["帮我查DCC商机状态","商机同步功能什么意思","门店衔接流程没明白"]),"hit":"是","note":note_yes([("history[1]","什么意思"),("history[2]","没明白"),("user_query","不懂")]),"scene":"DCC商机同步"},
    {"id":"DCC-002","diff":"easy","query":"电销商机的分配规则没明白是怎么设置的","history":h(["查看我的DCC商机","商机优先级不理解怎么判断","跟进记录看不懂怎么填写"]),"hit":"是","note":note_yes([("history[1]","不理解"),("history[2]","看不懂"),("user_query","没明白")]),"scene":"DCC商机同步"},
    {"id":"DCC-003","diff":"easy","query":"再说一遍，DCC商机怎么同步到门店","history":h(["查DCC待跟进商机","商机衔接流程不懂","门店接单流程没看懂"]),"hit":"是","note":note_yes([("history[1]","不懂"),("history[2]","没看懂"),("user_query","再说一遍")]),"scene":"DCC商机同步"},
    {"id":"DCC-004","diff":"easy","query":"商机跟进状态更新我不理解是什么意思","history":h(["查电销商机列表","商机状态什么意思","跟进阶段没明白怎么定义"]),"hit":"是","note":note_yes([("history[1]","什么意思"),("history[2]","没明白"),("user_query","不理解")]),"scene":"DCC商机同步"},
    {"id":"DCC-005","diff":"easy","query":"DCC商机转化流程看不懂是什么逻辑","history":h(["需要跟进电销商机","商机评分系统没听懂","转化标准不明白是什么"]),"hit":"是","note":note_yes([("history[1]","没听懂"),("history[2]","不明白"),("user_query","看不懂")]),"scene":"DCC商机同步"},
    {"id":"DCC-006","diff":"easy","query":"商机优先级排序没明白什么意思啊","history":h(["查高优先级商机","商机分级不理解怎么算","优先级规则没看懂是什么标准"]),"hit":"是","note":note_yes([("history[1]","不理解"),("history[2]","没看懂"),("user_query","没明白"),("user_query","什么意思")]),"scene":"DCC商机同步"},
    {"id":"DCC-007","diff":"medium","query":"说人话，DCC商机怎么按优先级分配给门店","history":h(["查待分配商机","商机分配规则啥意思","门店接单流程没看懂"]),"hit":"是","note":note_yes([("history[1]","啥意思"),("history[2]","没看懂"),("user_query","说人话")]),"scene":"DCC商机同步"},
    {"id":"DCC-008","diff":"medium","query":"能简单点吗，电销商机同步到门店的步骤","history":h(["查DCC商机状态","商机同步机制啥玩意","这个衔接流程这是啥"]),"hit":"是","note":note_yes([("history[1]","啥玩意"),("history[2]","这是啥"),("user_query","能简单点吗")]),"scene":"DCC商机同步"},
    {"id":"DCC-009","diff":"medium","query":"这商机系统说人类能听懂的，就是想知道商机怎么跟进","history":h(["查待跟进商机","商机跟进规范换个说法讲吗","跟进记录没看懂怎么填"]),"hit":"是","note":note_yes([("history[1]","换个说法"),("history[2]","没看懂"),("user_query","说人类能听懂的")]),"scene":"DCC商机同步"},
    {"id":"DCC-010","diff":"hard","query":"商机转化路径你再说说，还是没明白关键环节","history":h(["查高意向商机","商机转化步骤这个我有点没整明白","怎么确认商机已同步到门店","这个状态变更什么鬼还没到我这里"]),"hit":"是","note":note_yes([("history[1]","没整明白(匹配'没.*明白')"),("history[3]","什么鬼"),("user_query","再说说(匹配'(再|重新).*说')"),("user_query","没明白")]),"scene":"DCC商机同步"},
    {"id":"DCC-011","diff":"easy","query":"我今天有几个DCC商机需要跟进？","history":h([]),"hit":"否","note":note_no_empty(),"scene":"DCC商机同步"},
    {"id":"DCC-012","diff":"easy","query":"DCC商机的跟进优先级怎么看？","history":h(["查我的商机列表","商机系统不懂怎么登录"]),"hit":"否","note":note_no_few([("history[1]","不懂")]),"scene":"DCC商机同步"},
    {"id":"DCC-013","diff":"medium","query":"本周新增DCC商机有多少？","history":h(["查本月商机总数","门店接单量统计","高意向商机转化率"]),"hit":"否","note":note_no_zero(3),"scene":"DCC商机同步"},
    {"id":"DCC-014","diff":"hard","query":"DCC商机的平均响应时间是多少？","history":h(["查DCC商机状态","商机响应规则我不理解","商机处理时效怎么算","门店跟进率统计","这个时效统计没看懂是什么口径"]),"hit":"否","note":note_no_boundary([("history[1]","不理解"),("history[4]","没看懂")]),"scene":"DCC商机同步"},
    {"id":"DCC-015","diff":"hard","query":"这个商机我不确定要不要转给门店，意向不够明确","history":h(["查商机详情","客户上次来电是什么时候","商机质量怎么判断","犹豫型客户怎么处理比较好"]),"hit":"否","note":note_no_nearmiss("不确定/犹豫型"),"scene":"DCC商机同步"},

    # ===== 其他 =====
    {"id":"其他-001","diff":"easy","query":"你说的功能我不懂，能再给我解释一下吗","history":h(["今天有什么新消息吗","这个助手功能什么意思","帮助文档没明白怎么看"]),"hit":"是","note":note_yes([("history[1]","什么意思"),("history[2]","没明白"),("user_query","不懂")]),"scene":"其他"},
    {"id":"其他-002","diff":"easy","query":"上次说的功能没明白是什么操作","history":h(["有没有什么新功能","这个通知系统不理解","操作指南看不懂在哪里"]),"hit":"是","note":note_yes([("history[1]","不理解"),("history[2]","看不懂"),("user_query","没明白")]),"scene":"其他"},
    {"id":"其他-003","diff":"easy","query":"再说一遍，这个助手能做什么","history":h(["助手有什么功能","这功能使用说明不懂","功能列表没看懂怎么看"]),"hit":"是","note":note_yes([("history[1]","不懂"),("history[2]","没看懂"),("user_query","再说一遍")]),"scene":"其他"},
    {"id":"其他-004","diff":"easy","query":"这个助手的反馈功能我不理解是什么意思","history":h(["有问题找谁反馈","反馈渠道什么意思","使用问题没明白怎么提交"]),"hit":"是","note":note_yes([("history[1]","什么意思"),("history[2]","没明白"),("user_query","不理解")]),"scene":"其他"},
    {"id":"其他-005","diff":"easy","query":"助手的权限申请流程看不懂是什么步骤","history":h(["怎么申请权限","权限审批没听懂流程","审批状态不明白怎么看"]),"hit":"是","note":note_yes([("history[1]","没听懂"),("history[2]","不明白"),("user_query","看不懂")]),"scene":"其他"},
    {"id":"其他-006","diff":"easy","query":"这个功能说明没明白什么意思啊","history":h(["助手最近有更新吗","新功能不理解怎么用","更新内容没看懂是什么改动"]),"hit":"是","note":note_yes([("history[1]","不理解"),("history[2]","没看懂"),("user_query","没明白"),("user_query","什么意思")]),"scene":"其他"},
    {"id":"其他-007","diff":"medium","query":"说人话，这个助手主要能帮我做什么","history":h(["助手有什么能力","功能范围啥意思","操作逻辑没看懂"]),"hit":"是","note":note_yes([("history[1]","啥意思"),("history[2]","没看懂"),("user_query","说人话")]),"scene":"其他"},
    {"id":"其他-008","diff":"medium","query":"能简单点吗，怎么反馈系统问题","history":h(["遇到问题找谁","反馈流程啥玩意","这个问题提交这是啥操作"]),"hit":"是","note":note_yes([("history[1]","啥玩意"),("history[2]","这是啥"),("user_query","能简单点吗")]),"scene":"其他"},
    {"id":"其他-009","diff":"medium","query":"这个助手说人类能听懂的，我就想知道怎么用","history":h(["助手功能介绍","操作说明换个说法讲吗","使用指南没看懂"]),"hit":"是","note":note_yes([("history[1]","换个说法"),("history[2]","没看懂"),("user_query","说人类能听懂的")]),"scene":"其他"},
    {"id":"其他-010","diff":"hard","query":"这个功能你再说说，还是没搞清楚怎么触发","history":h(["助手有哪些功能","触发逻辑我有点没整明白","具体什么场景下会自动推荐","推荐出来的这什么鬼不是我问的内容"]),"hit":"是","note":note_yes([("history[1]","没整明白(匹配'没.*明白')"),("history[3]","什么鬼"),("user_query","再说说(匹配'(再|重新).*说')")]),"scene":"其他"},
    {"id":"其他-011","diff":"easy","query":"助手能帮我查什么信息？","history":h([]),"hit":"否","note":note_no_empty(),"scene":"其他"},
    {"id":"其他-012","diff":"easy","query":"这个助手怎么切换语言？","history":h(["助手功能查询","助手系统不懂怎么配置"]),"hit":"否","note":note_no_few([("history[1]","不懂")]),"scene":"其他"},
    {"id":"其他-013","diff":"medium","query":"助手最近有哪些功能更新？","history":h(["最新版本是什么","有哪些新功能","更新日志在哪里看"]),"hit":"否","note":note_no_zero(3),"scene":"其他"},
    {"id":"其他-014","diff":"hard","query":"助手的数据安全是怎么保障的？","history":h(["数据存储在哪里","我的信息安全不理解","数据访问权限怎么控制","隐私设置在哪里","这个权限控制没看懂是什么标准"]),"hit":"否","note":note_no_boundary([("history[1]","不理解"),("history[4]","没看懂")]),"scene":"其他"},
    {"id":"其他-015","diff":"hard","query":"我也不确定要问什么，就是觉得助手效果不太好用","history":h(["随便问问","助手一般都能回答什么","哪些问题比较适合问","效果不理想的话怎么反馈"]),"hit":"否","note":note_no_nearmiss("不确定/不理想"),"scene":"其他"},
]

# Verify counts
print(f"Total rows: {len(rows)}")
from collections import Counter
scene_counts = Counter(r["scene"] for r in rows)
print("By scene:", dict(scene_counts))

# Write to Excel
wb = load_workbook(r"D:\wy_liuxiaoyang\Downloads\SalesAgent数据闭环评测题目 (1).xlsx")
ws = wb.active

# Style helpers
header_font = Font(name="Arial", bold=True, size=11)
cell_font = Font(name="Arial", size=10)
header_fill = PatternFill("solid", fgColor="366092")
alt_fill = PatternFill("solid", fgColor="D9E1F2")
wrap_align = Alignment(wrap_text=True, vertical="top")
center_align = Alignment(horizontal="center", vertical="top", wrap_text=True)
thin = Side(style="thin", color="B8CCE4")
border = Border(left=thin, right=thin, top=thin, bottom=thin)

headers = ["ID", "难度", "user_query", "history_queries", "预期命中L2", "备注", "场景"]
col_widths = [14, 10, 40, 60, 14, 60, 14]

# Clear sheet and rewrite
ws.delete_rows(1, ws.max_row)

# Header row
for col_idx, (hdr, width) in enumerate(zip(headers, col_widths), 1):
    cell = ws.cell(row=1, column=col_idx, value=hdr)
    cell.font = Font(name="Arial", bold=True, size=11, color="FFFFFF")
    cell.fill = header_fill
    cell.alignment = center_align
    cell.border = border
    ws.column_dimensions[get_column_letter(col_idx)].width = width

ws.row_dimensions[1].height = 22

# Data rows
for row_idx, r in enumerate(rows, 2):
    vals = [r["id"], r["diff"], r["query"], r["history"], r["hit"], r["note"], r["scene"]]
    fill = alt_fill if row_idx % 2 == 0 else None
    for col_idx, val in enumerate(vals, 1):
        cell = ws.cell(row=row_idx, column=col_idx, value=val)
        cell.font = cell_font
        cell.border = border
        if col_idx in (1, 2, 5, 7):
            cell.alignment = center_align
        else:
            cell.alignment = wrap_align
        if fill:
            cell.fill = fill
    ws.row_dimensions[row_idx].height = 55

out = r"D:\wy_liuxiaoyang\Downloads\SalesAgent数据闭环评测题目 (1).xlsx"
wb.save(out)
print(f"Saved: {out}")
