"""Labels for the Cup Centre, selected from the game's saved language."""
import sqlite3

from club_store import get_meta


KEYS = ('overview', 'league', 'group_stage', 'knockout', 'scorers', 'assists',
        'schedule', 'lineup', 'standings', 'match_details', 'back')
ROWS = {
    'zha': '赛事概况|联赛阶段|小组赛阶段|淘汰赛晋级图|进球榜|助攻榜|赛程|阵容|积分榜|比赛详情|返回',
    'chi': '賽事概況|聯賽階段|小組賽階段|淘汰賽晉級圖|進球榜|助攻榜|賽程|陣容|積分榜|比賽詳情|返回',
    'eng': 'Competition overview|League phase|Group stage|Knockout bracket|Top scorers|Top assists|Fixtures|Squad|Standings|Match details|Back',
    'fra': 'Aperçu de la compétition|Phase de ligue|Phase de groupes|Tableau final|Meilleurs buteurs|Meilleurs passeurs|Calendrier|Effectif|Classement|Détails du match|Retour',
    'ger': 'Wettbewerbsübersicht|Ligaphase|Gruppenphase|K.-o.-Baum|Torjäger|Vorlagengeber|Spielplan|Aufstellung|Tabelle|Spieldetails|Zurück',
    'ita': 'Riepilogo competizione|Fase campionato|Fase a gironi|Tabellone a eliminazione diretta|Marcatori|Assist|Calendario|Rosa|Classifica|Dettagli partita|Indietro',
    'spa': 'Resumen de la competición|Fase de liga|Fase de grupos|Cuadro eliminatorio|Goleadores|Asistencias|Calendario|Plantilla|Clasificación|Detalles del partido|Volver',
    'jpn': '大会概要|リーグフェーズ|グループステージ|決勝トーナメント表|得点ランキング|アシストランキング|日程|チーム編成|順位表|試合詳細|戻る',
    'kor': '대회 개요|리그 페이즈|조별 리그|토너먼트 대진표|득점 순위|도움 순위|경기 일정|선수단|순위표|경기 상세|뒤로',
    'pol': 'Informacje o rozgrywkach|Faza ligowa|Faza grupowa|Drabinka pucharowa|Strzelcy|Asystenci|Terminarz|Skład|Tabela|Szczegóły meczu|Wstecz',
    'por': 'Resumo da competição|Fase de liga|Fase de grupos|Quadro da fase a eliminar|Melhores marcadores|Mais assistências|Calendário|Plantel|Classificação|Detalhes do jogo|Voltar',
    'bra': 'Resumo da competição|Fase de liga|Fase de grupos|Chave do mata-mata|Artilheiros|Líderes de assistências|Calendário|Elenco|Classificação|Detalhes da partida|Voltar',
    'rus': 'Обзор турнира|Общий этап|Групповой этап|Сетка плей-офф|Бомбардиры|Ассистенты|Расписание|Состав|Таблица|Сведения о матче|Назад',
    'tur': 'Turnuva özeti|Lig aşaması|Grup aşaması|Eleme tablosu|Gol krallığı|Asist sıralaması|Fikstür|Kadro|Puan durumu|Maç ayrıntıları|Geri',
    'ara': 'نظرة عامة على البطولة|مرحلة الدوري|مرحلة المجموعات|جدول الأدوار الإقصائية|الهدافون|أفضل صانعي الأهداف|جدول المباريات|التشكيلة|الترتيب|تفاصيل المباراة|رجوع',
    'ind': 'Ringkasan kompetisi|Fase liga|Fase grup|Bagan gugur|Pencetak gol terbanyak|Assist terbanyak|Jadwal|Skuad|Klasemen|Detail pertandingan|Kembali',
    'tha': 'ภาพรวมการแข่งขัน|รอบลีก|รอบแบ่งกลุ่ม|สายรอบน็อกเอาต์|อันดับดาวซัลโว|อันดับแอสซิสต์|ตารางแข่ง|ทีม|ตารางคะแนน|รายละเอียดการแข่งขัน|ย้อนกลับ',
}
ALIASES = {'en': 'eng', 'en-us': 'eng', 'zh-cn': 'zha', 'zh-tw': 'chi',
           'use': 'eng', 'mex': 'spa', 'ags': 'spa', 'chl': 'spa', 'man': 'zha', 'can': 'chi'}

HOME_TITLES = {
    'zha': ('三大杯赛', '项目链接'), 'chi': ('三大盃賽', '專案連結'),
    'eng': ('Cup competitions', 'Project links'), 'fra': ('Compétitions de coupe', 'Liens du projet'),
    'ger': ('Pokalwettbewerbe', 'Projektlinks'), 'ita': ('Coppe', 'Link del progetto'),
    'spa': ('Competiciones de copa', 'Enlaces del proyecto'), 'jpn': ('カップ戦', 'プロジェクトのリンク'),
    'kor': ('컵 대회', '프로젝트 링크'), 'pol': ('Rozgrywki pucharowe', 'Linki projektu'),
    'por': ('Competições de taça', 'Ligações do projeto'), 'bra': ('Competições de copa', 'Links do projeto'),
    'rus': ('Кубковые турниры', 'Ссылки проекта'), 'tur': ('Kupa turnuvaları', 'Proje bağlantıları'),
    'ara': ('بطولات الكأس', 'روابط المشروع'), 'ind': ('Kompetisi piala', 'Tautan proyek'),
    'tha': ('การแข่งขันฟุตบอลถ้วย', 'ลิงก์โครงการ'),
}
LAN_HOME_TITLES = {
    'zha': '局域网好友赛', 'chi': '區域網路好友賽', 'eng': 'LAN Friend Match',
    'fra': 'Match amical en réseau local', 'ger': 'LAN-Freundschaftsspiel',
    'ita': 'Amichevole in LAN', 'spa': 'Partido amistoso en red local',
    'jpn': 'LANフレンドマッチ', 'kor': 'LAN 친구 매치', 'pol': 'Mecz towarzyski w sieci LAN',
    'por': 'Jogo amigável em rede local', 'bra': 'Partida amistosa em rede local',
    'rus': 'Товарищеский матч по локальной сети', 'tur': 'Yerel Ağ Arkadaş Maçı',
    'ara': 'مباراة ودية عبر الشبكة المحلية', 'ind': 'Laga Persahabatan LAN', 'tha': 'แมตช์กระชับมิตรผ่าน LAN',
}
COMPETITION_TITLES = {
    'zha': ('欧冠', '世界杯', '欧洲杯'), 'chi': ('歐冠', '世界盃', '歐洲盃'),
    'eng': ('Champions League', 'World Cup', 'EURO 2024'),
    'fra': ('Ligue des champions', 'Coupe du monde', 'EURO 2024'),
    'ger': ('Champions League', 'Weltmeisterschaft', 'Europameisterschaft 2024'),
    'ita': ('Champions League', 'Coppa del Mondo', 'Europei 2024'),
    'spa': ('Liga de Campeones', 'Copa Mundial', 'Eurocopa 2024'),
    'jpn': ('チャンピオンズリーグ', 'ワールドカップ', 'EURO 2024'),
    'kor': ('챔피언스리그', '월드컵', '유로 2024'),
    'pol': ('Liga Mistrzów', 'Mistrzostwa Świata', 'Mistrzostwa Europy 2024'),
    'por': ('Liga dos Campeões', 'Campeonato do Mundo', 'EURO 2024'),
    'bra': ('Liga dos Campeões', 'Copa do Mundo', 'Eurocopa 2024'),
    'rus': ('Лига чемпионов', 'Чемпионат мира', 'Евро-2024'),
    'tur': ('Şampiyonlar Ligi', 'Dünya Kupası', 'EURO 2024'),
    'ara': ('دوري أبطال أوروبا', 'كأس العالم', 'بطولة أمم أوروبا 2024'),
    'ind': ('Liga Champions', 'Piala Dunia', 'EURO 2024'),
    'tha': ('แชมเปียนส์ลีก', 'ฟุตบอลโลก', 'ยูโร 2024'),
}


def competition_title(code, mode):
    index = ('UCL', 'WORLD_CUP', 'EURO').index(mode)
    row = COMPETITION_TITLES.get(code)
    if row:
        return row[index]
    return COMPETITION_TITLES['zha'][index]


def home_title(code, key, fallback):
    if key == 'fps':
        return fallback
    if key == 'lan' and code in LAN_HOME_TITLES:
        return LAN_HOME_TITLES[code]
    if code in HOME_TITLES and key in ('cups', 'links'):
        return HOME_TITLES[code][key == 'links']
    return home_text(code, fallback)


def home_text(code, value, separator=' / '):
    zh, sep, en = value.partition(separator)
    return bilingual(code, zh, en) if sep and code in ('zha', 'eng') else value


def language(conn):
    try:
        saved = get_meta(conn, 'game_language').lower()
    except sqlite3.OperationalError as error:
        if str(error) != 'no such table: meta':
            raise
        saved = ''
    return ALIASES.get(saved, saved)


def labels(code):
    return dict(zip(KEYS, ROWS.get(code, ROWS['zha']).split('|'), strict=True))


def report_language(conn, override=None):
    if override in ('zha', 'eng'):
        return override
    current = language(conn)
    return current if current in ROWS else 'zha'


def single(code, zh, en):
    return zh if code in ('zha', 'chi', '') else en


def bilingual(code, zh, en):
    if code == 'zha':
        return zh
    if code == 'eng':
        return en
    return f'{zh} / {en}'
