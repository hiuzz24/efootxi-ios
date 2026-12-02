"""Bilingual per-feature help for the original in-game home banners.

Pure display data: opening a guide neither changes a player nor claims a gift.
Both languages appear together because the banner schema has no language key.
"""
from __future__ import annotations
import json

FIELDS=('purpose','entry','operation','saving')
HEADINGS=('用途 / Purpose','入口 / Where to find it','操作 / How to use it','保存与限制 / Saving and limits')

# Each field has a Chinese paragraph and its matching English paragraph.
GUIDES=(
    ('players','本期球员 / Current players',(
        ('查看本期已经开放的球员卡，区分卡片版本、等级上限与固有技巧。',
         'Review the current available cards, their versions, level limits and original skills.'),
        ('进入签约区域的 newest 卡池，或在 GP 球员签约页面按姓名搜索。',
         'Open the newest pack in the signing area, or search by name in GP player signing.'),
        ('打开球员详情后核对卡片版本，再选择签约；已经持有的卡可在「球员」列表查看和培养。',
         'Check the version in player details before signing. View and develop owned copies in Players.'),
        ('同名不同版本与不同副本分别保存。未开放卡不进入可签约目录；POTW 固定1级，不通过普通升级提高上限。',
         'Versions and owned copies are saved separately. Unreleased cards are unavailable; POTW cards retain a fixed level limit of 1.'),
    )),
    ('diy','DIY 卡包 / DIY pack',(
        ('收录本项目的11张原创球员卡，可单独查看、培养并加入比赛计划。',
         'The project includes eleven custom cards that can be viewed, developed and used in Game Plans.'),
        ('进入抽卡区域第一位的 DIY 卡包，或在「球员」列表查找已经领取的卡。',
         'Open the first pack, DIY, in the draw area, or find already received copies in Players.'),
        ('查看卡片详情后选择抽取或 GP 签约；将需要的副本放入当前比赛计划。',
         'Review a card before drawing or signing it with GP, then add the desired copy to a Game Plan.'),
        ('每张卡按首次赠送规则领取一次，已领取或已解约不会因重启重新赠送。同卡的培养与技巧按副本保存；卡面与比赛外观的修订仍以实际显示为准。',
         'Each card is gifted once under the initial gift policy. Restarting does not replace claimed or released gifts. Development and skills belong to each copy; artwork and match appearance remain subject to the current visual revision.'),
    )),
    ('editor','球员编辑器 / Player editor',(
        ('将当前持有副本的等级上限提高到100，调整逆足能力或补充可训练增能槽。',
         'Raise an owned copy’s level limit to 100, adjust its weak foot or open a trainable booster slot.'),
        ('在「球员」中打开需要修改的副本，从球员操作菜单进入编辑器。',
         'Open the owned copy in Players and choose the editor from its action menu.'),
        ('逐项选择后按「应用」保存；返回会放弃未保存选择。保存后重新打开球员详情查看结果，再继续训练。',
         'Choose settings and press Apply. Going back discards unsaved choices. Reopen player details after saving before continuing training.'),
        ('仅影响当前副本；整张卡最多两个增能槽，固定增能受到保护。不能直接编辑基础能力、惯用脚或固有技巧。重置会撤销编辑器培养及新增槽，新增槽内的增能一并撤销，已训练额外技巧保留。',
         'Only this copy changes. Cards have at most two booster slots and fixed boosters are protected. Base abilities, preferred foot and original skills cannot be edited directly. Reset removes editor progression and added slots, including effects in those slots, while retaining learned additional skills.'),
    )),
    ('skills','20 个额外技巧槽 / 20 additional skill slots',(
        ('为同一个持有副本训练最多 20 个额外技巧，配合原有技巧使用。',
         'Train up to 20 additional skills on an owned copy alongside its original skills.'),
        ('打开持有球员的操作菜单，进入技巧训练。',
         'Open Skill Training from the owned player’s action menu.'),
        ('选择允许训练的槽位并确认训练；训练完成后重新打开技巧列表核对结果。',
         'Choose an available training slot and confirm, then reopen the skill list to check the result.'),
        ('额外技巧按副本保存，固定技巧保留。可训练项目以该球员的训练页面为准。',
         'Additional skills are saved per copy alongside the fixed skills. The player’s training page shows the available actions.'),
    )),
    ('trending','POTW 技巧训练 / POTW skill training',(
        ('让状态火热及 POTW 卡使用额外技巧训练，同时保留它们的固定等级规则。',
         'Use additional Skill Training on Trending and POTW cards while retaining their fixed level rules.'),
        ('在「球员」中选择已持有的 POTW 副本，打开操作菜单中的技巧训练。',
         'Choose an owned POTW copy in Players and open Skill Training from its action menu.'),
        ('按可用槽位选择并确认训练，完成后在该副本的技巧列表查看新增结果。',
         'Select an available slot, confirm training and review the learned skill on that copy.'),
        ('已训练技巧随副本保存。开放技巧训练不等于开放普通升级或加点；本期 POTW 仍为1级、上限1级。',
         'Learned skills are saved with the copy. Skill Training does not unlock normal levelling or progression points; the current POTW cards remain at level 1 with a level limit of 1.'),
    )),
    ('boosters','增能类型与强度 / Booster type and strength',(
        ('为可训练槽选择永久增能类型与该类型真实存在的强度。',
         'Choose a permanent booster type and an available strength for a trainable slot.'),
        ('从持有球员的操作菜单进入增能制作，选择已有可训练槽。需要新增槽时先使用编辑器。',
         'Open Booster Crafting from the owned player’s action menu and select a trainable slot. Use the editor first if another slot needs to be opened.'),
        ('先选类型，再选强度；蓝色信息按钮可查看属性、幅度与适用说明。核对最终选择后确认制作。',
         'Select the type, then its strength. The blue information button explains attributes, strength and applicability. Check the final selection before confirming.'),
        ('结果按副本保存，固定增能不能改写。整张卡最多两个槽；每种类型只展示真实存在的强度，切换类型不保证存在同样的最高档位。',
         'The result is saved per copy and fixed boosters cannot be overwritten. A card has at most two slots. Only existing strengths are offered; a different type may not have the same maximum strength.'),
    )),
    ('search','球员姓名搜索 / Player name search',(
        ('用中文或英文姓名缩小球员列表，快速定位需要的版本与副本。',
         'Narrow player lists with Chinese or English names to find versions and owned copies.'),
        ('在球员仓库、GP 球员商店或比赛计划选人列表顶部使用搜索入口。',
         'Use the search entry at the top of player storage, the GP player shop or Game Plan player selection.'),
        ('输入姓名并确认；清空查询可回到当前范围的完整列表。先检查当前筛选条件，再核对同名卡片版本。',
         'Enter a name and confirm. Clear the query to restore the current scope’s full list. Check active filters and distinguish versions with the same name.'),
        ('搜索只改变显示结果，不出售、转移或新增球员。列表可能分批载入；训练或编辑保存后会刷新，未修改时尽量保留排序和滚动位置。',
         'Searching only filters the display; it does not sell, move or add players. Lists may load in batches. Training or saved edits refresh the list; unchanged lists retain sorting and scroll position where supported.'),
    )),
    ('plans','二十套比赛计划 / Twenty Game Plans',(
        ('为不同阵容、教练与打法分别保存比赛计划，最多二十套。',
         'Save up to twenty Game Plans for different squads, managers and approaches.'),
        ('进入比赛计划，打开计划列表并选择需要编辑或使用的一套。',
         'Open Game Plan and its plan list, then select the plan to edit or use.'),
        ('新建或复制计划，调整教练、阵容及位置后使用游戏内保存或确认操作；开赛前检查当前主计划。',
         'Create or copy a plan, change its manager, squad and positions, then save or confirm in the game. Check the active main plan before a match.'),
        ('原有计划与主计划继续保留。计划保存的是阵容配置，不会复制球员；同一持有副本仍遵循原有选人限制。',
         'Existing plans and the main plan are retained. A plan stores a squad configuration and does not create player copies. Normal selection restrictions still apply.'),
    )),
    ('stadium','球场与比赛设置 / Stadium and match settings',(
        ('选择球场、自定义用球及资源齐全的球场装饰；人机组别和我的联赛共用适用的比赛设置。',
         'Choose stadiums, balls and available stadium decorations. Applicable match settings are shared by AI Divisions and My League.'),
        ('打开游戏内比赛设置或自定义球场页面；开赛前在对应选项中检查主客场安排。',
         'Open Match Settings or the custom stadium page, and check the home and away setup before starting.'),
        ('选择球场、草皮、球网、入场、看台或进球效果等页面允许的项目，按保存或确认后再开赛。',
         'Choose the stadium, pitch, net, entrance, stands or goal effects available on the page, then save or confirm before starting.'),
        ('手动配置保存后继续使用。不同模式与主客场可能采用不同选项，只有已具备素材的项目才开放；具体效果仍以当前模式实际渲染为准。',
         'Saved manual choices are retained. Options can differ by mode and home or away status; only items with available assets are enabled. Actual rendering depends on the current mode.'),
    )),
    ('shop','GP 球员与教练签约 / GP player and manager signing',(
        ('通过 GP 签约当前目录中已经完整可用的球员版本和教练。',
         'Use GP to sign player versions and managers that are complete and available in the current catalogue.'),
        ('进入签约区域，打开球员或教练的 GP 签约页面；球员列表可使用姓名搜索。',
         'Open the player or manager GP signing page in the signing area. Player lists support name search.'),
        ('查看版本、等级和能力后确认签约，再到持有列表检查新增对象。',
         'Review the version, level and abilities before confirming, then check the newly signed item in the owned list.'),
        ('签约结果保存到本地持有列表，货币继续按本项目设定保持。未推出、资料未完整或暂不兼容的版本不列作可用；同名不同版本不能混为一张。',
         'Signed items are saved locally and currency follows this project’s existing fixed-balance policy. Unreleased, incomplete or unsupported versions are unavailable. Versions sharing a name remain distinct.'),
    )),
    ('kits','特殊球衣 / Special kits',(
        ('选择已有完整资源的节日与活动球衣，作为本方比赛球衣使用。',
         'Select supported holiday and event kits for your team.'),
        ('打开本方球队的球衣选择页面，在可用球衣中查找特殊款式。',
         'Open your team’s kit selection page and find special designs among the available kits.'),
        ('选择需要的球衣并确认，开赛前检查双方颜色；如相近可重新选择。',
         'Select and confirm a kit. Check both teams’ colours before kickoff and change yours if needed.'),
        ('手动选择会保存；球衣只改变外观。我的联赛按本方球队及已选特殊球衣处理，不能据此保证每支球队都有第三球衣。',
         'Manual choices are saved and kits change appearance only. My League respects your team and selected special kits; this does not mean every club has a third kit.'),
    )),
    ('patches','启动补丁选择 / Startup patch selection',(
        ('按已提供的资源切换欧冠或英超补丁外观。',
         'Switch between the available Champions League and Premier League patch resources.'),
        ('重新启动游戏，在进入游戏前的补丁选择页面操作。',
         'Restart the game and use the patch selection page before entering.'),
        ('选择补丁并按页面完成资源准备；Continue 沿用上次成功选择。下载或更新页可切换中文与英文。',
         'Select a patch and complete its resource preparation. Continue reuses the last successful selection. Chinese and English are available on the download or update page.'),
        ('成功选择与页面语言会保存。切换保留存档及共用资源；尚无素材的原版或世界杯选项不算已开放。资源准备中请等待页面完成。',
         'Successful selection and page language are saved. Switching retains saves and shared resources. Original and World Cup options awaiting assets are not available. Let the resource page finish preparation.'),
    )),
    ('fps','90 / 120 fps 帧率设置 / Frame-rate settings',(
        ('在游戏原生帧率菜单中选择90或120 fps目标，以适配支持的设备。',
         'Choose a 90 or 120 fps target in the game’s native frame-rate menu on a supported device.'),
        ('进入游戏设置中的画面或帧率页面，打开帧率选项。',
         'Open the graphics or frame-rate page in Game Settings.'),
        ('选择目标帧率并确认保存；返回游戏检查流畅度，必要时改回较低选项。',
         'Select and save a target, then check gameplay smoothness. Choose a lower setting if needed.'),
        ('选择会保存，但实际帧率仍受屏幕刷新率、设备性能和温度影响。菜单可选不等于所有设备都能稳定达到该帧率，旧机型仍需实际验证。',
         'The selection is saved. Actual frame rate depends on display refresh rate, performance and temperature. An available menu option does not guarantee sustained output on every device; older devices require testing.'),
    )),
)


def records():
    result=[]
    for number,(key,title,paragraphs)in enumerate(GUIDES,1):
        body='\n\n'.join(heading+'\n'+zh+'\n'+en for heading,(zh,en)in zip(HEADINGS,paragraphs))
        result.append(dict(key=key,news_id=140200+number,title=title,body=body,
            sections={field:dict(zh=pair[0],en=pair[1])for field,pair in zip(FIELDS,paragraphs)}))
    if len(result)!=13 or len({r['news_id']for r in result})!=13:
        raise ValueError('home feature help identity mismatch')
    return result


def guide(key):
    return next((row for row in records()if row['key']==key),None)


CONTACT_ID = 140215


def detail_json(feature_id):
    """Read-only text bridge; an unknown ID never opens an unrelated article."""
    if type(feature_id)is not int:
        raise ValueError('feature help requires an integer identity')
    row=next((r for r in records()if r['news_id']==feature_id),None)
    if row is None:
        raise ValueError('unknown home feature help identity')
    return json.dumps(dict(id=feature_id,title=row['title'],body=row['body'],
                           read_only=True,languages=['zh','en']),ensure_ascii=False,separators=(',',':'))
