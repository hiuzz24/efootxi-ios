"""Editor UI strings selected by the game's dt261 language, never OS locale.

These are translations for the new editor, not fabricated Konami StringIDs.
Native appearance option names are supplied separately from their real catalog.
"""
from __future__ import annotations

_FORM_KEYS = ('title', 'apply', 'reset', 'cancel', 'close', 'loading', 'weak_accuracy',
        'weak_usage', 'cap100', 'open_slot', 'slots', 'saved', 'syncing',
        'sync_error', 'reset_confirm', 'stale', 'busy', 'invalid', 'unavailable',
        'protected', 'low', 'medium', 'high', 'very_high', 'slot_limit',
        'shirt', 'socks', 'boots', 'celebration', 'appearance',
        'review_changes', 'unsaved_changes', 'discard_changes', 'official_slots')
KEYS = (*_FORM_KEYS, 'attack_style', 'defence_style', 'training_tab', 'styles_tab',
        'search_options', 'no_results', 'style_saved_on_select', 'weak_tab')

_ROWS = {
    'en': 'Player editor|Apply|Reset player|Cancel|Close|Loading…|Weak foot accuracy|Weak foot usage|Raise level limit to 100|Unlock next booster slot|Booster slots|Saved and refreshed|Refreshing player…|Saved. Refresh is pending; retry before training.|Restore pre-editor level and XP, remove progression and added booster slots. Learned skills are kept.|This player changed. Reopen the editor.|Finish the current match first.|This change is not supported.|The local game service is not ready.|Only this owned copy changes. Original card data and fixed boosters stay unchanged.|Low|Medium|High|Very high|This card already has two booster slots.|Shirt|Socks|Boots|Goal celebration|Appearance',
    'zh-CN': '球员编辑器|应用|重置球员|取消|关闭|加载中…|逆足精度|逆足使用能力|等级上限提高到100|开启下一个可训练增能槽|增能槽位|已保存并刷新|正在刷新球员…|已保存，尚未刷新，请先重试同步再训练。|恢复编辑前等级和经验，撤销加点并关闭新增增能槽。保留已训练的额外技巧。|球员数据已变化，请重新打开编辑器。|请先结束当前比赛。|不支持这项修改。|本地游戏服务尚未就绪。|只修改当前持有副本，原始卡片数据和固定增能保持不变。|低|中|高|很高|这张卡已有两个增能槽位。|球衣|球袜|球鞋|进球庆祝|外观',
    'zh-TW': '球員編輯器|套用|重設球員|取消|關閉|載入中…|非慣用腳準確度|非慣用腳使用能力|等級上限提高至100|開啟下一個可訓練加成欄位|加成欄位|已儲存並更新|正在更新球員…|已儲存，尚未更新，請先重試同步再訓練。|恢復編輯前等級及經驗，撤銷能力分配並關閉新增加成欄位。保留已訓練的額外技巧。|球員資料已變更，請重新開啟編輯器。|請先結束目前比賽。|不支援這項修改。|本機遊戲服務尚未就緒。|只修改目前持有副本，原始卡片資料及固定加成維持不變。|低|中|高|極高|這張卡已有兩個加成欄位。|球衣|球襪|球鞋|進球慶祝|外觀',
    'ja': '選手エディター|適用|選手をリセット|キャンセル|閉じる|読み込み中…|逆足精度|逆足頻度|レベル上限を100にする|次の育成用ブースター枠を開放|ブースター枠|保存・更新しました|選手を更新中…|保存済みです。育成前に同期を再試行してください。|編集前のレベルと経験値に戻し、能力配分と追加枠を解除します。習得した追加スキルは保持します。|選手データが変更されました。開き直してください。|現在の試合を終了してください。|この変更には対応していません。|ローカルゲームサービスの準備ができていません。|この所持選手のみ変更します。元のカードデータと固定ブースターは変更しません。|低い|普通|高い|最高|ブースター枠はすでに2つあります。|ユニフォーム|ソックス|スパイク|ゴールパフォーマンス|外見',
    'ko': '선수 편집기|적용|선수 초기화|취소|닫기|불러오는 중…|약한 발 정확도|약한 발 사용 빈도|레벨 상한을 100으로 올리기|다음 훈련 부스터 슬롯 열기|부스터 슬롯|저장 및 갱신 완료|선수 갱신 중…|저장되었습니다. 훈련 전에 동기화를 다시 시도하세요.|편집 전 레벨과 경험치를 복원하고 능력 배분과 추가 슬롯을 해제합니다. 훈련한 추가 기술은 유지합니다.|선수 데이터가 변경되었습니다. 편집기를 다시 여세요.|현재 경기를 먼저 끝내세요.|지원하지 않는 변경입니다.|로컬 게임 서비스가 준비되지 않았습니다.|선택한 보유 선수만 변경합니다. 원본 카드 데이터와 고정 부스터는 유지합니다.|낮음|보통|높음|매우 높음|이미 부스터 슬롯이 2개 있습니다.|유니폼|양말|축구화|골 세리머니|외형',
    'fr': 'Éditeur de joueur|Appliquer|Réinitialiser le joueur|Annuler|Fermer|Chargement…|Précision du mauvais pied|Usage du mauvais pied|Porter le niveau maximal à 100|Ouvrir le prochain emplacement de booster|Emplacements de booster|Enregistré et actualisé|Actualisation du joueur…|Enregistré. Réessayez la synchronisation avant tout entraînement.|Rétablir le niveau et l’expérience avant édition, annuler la progression et les emplacements ajoutés. Les techniques apprises sont conservées.|Ce joueur a changé. Rouvrez l’éditeur.|Terminez d’abord le match en cours.|Cette modification n’est pas prise en charge.|Le service de jeu local n’est pas prêt.|Seul cet exemplaire est modifié. La carte d’origine et les boosters fixes restent inchangés.|Faible|Moyen|Élevé|Très élevé|Cette carte possède déjà deux emplacements.|Maillot|Chaussettes|Chaussures|Célébration de but|Apparence',
    'de': 'Spielereditor|Anwenden|Spieler zurücksetzen|Abbrechen|Schließen|Wird geladen…|Schwacher Fuß: Präzision|Schwacher Fuß: Nutzung|Levelgrenze auf 100 erhöhen|Nächsten trainierbaren Boosterplatz öffnen|Boosterplätze|Gespeichert und aktualisiert|Spieler wird aktualisiert…|Gespeichert. Synchronisierung vor dem Training erneut versuchen.|Level und EP vor der Bearbeitung wiederherstellen, Fortschrittspunkte und hinzugefügte Plätze zurücksetzen. Erlernte Zusatzfähigkeiten bleiben erhalten.|Der Spieler wurde geändert. Editor erneut öffnen.|Beenden Sie zuerst das aktuelle Spiel.|Diese Änderung wird nicht unterstützt.|Der lokale Spieldienst ist noch nicht bereit.|Nur dieses Exemplar wird geändert. Ursprüngliche Kartendaten und feste Booster bleiben unverändert.|Niedrig|Mittel|Hoch|Sehr hoch|Diese Karte hat bereits zwei Boosterplätze.|Trikot|Stutzen|Schuhe|Torjubel|Aussehen',
    'it': 'Editor giocatore|Applica|Ripristina giocatore|Annulla|Chiudi|Caricamento…|Precisione piede debole|Uso piede debole|Porta il livello massimo a 100|Sblocca il prossimo slot allenabile|Slot potenziamento|Salvato e aggiornato|Aggiornamento giocatore…|Salvato. Riprova la sincronizzazione prima di allenare.|Ripristina livello ed esperienza precedenti, annulla lo sviluppo e gli slot aggiunti. Le abilità aggiuntive apprese restano.|Il giocatore è cambiato. Riapri l’editor.|Termina prima la partita in corso.|Questa modifica non è supportata.|Il servizio di gioco locale non è pronto.|Cambia solo questa copia. I dati originali e i potenziamenti fissi restano invariati.|Bassa|Media|Alta|Molto alta|Questa carta ha già due slot.|Maglia|Calzettoni|Scarpe|Esultanza|Aspetto',
    'es': 'Editor de jugadores|Aplicar|Restablecer jugador|Cancelar|Cerrar|Cargando…|Precisión de pierna mala|Uso de pierna mala|Subir el límite de nivel a 100|Desbloquear siguiente espacio entrenable|Espacios de potenciador|Guardado y actualizado|Actualizando jugador…|Guardado. Reintenta la sincronización antes de entrenar.|Restaura el nivel y la experiencia previos, elimina la progresión y los espacios añadidos. Se conservan las habilidades adicionales aprendidas.|El jugador ha cambiado. Abre de nuevo el editor.|Termina primero el partido actual.|Este cambio no es compatible.|El servicio local del juego no está listo.|Solo cambia esta copia. Los datos originales y los potenciadores fijos no se modifican.|Baja|Media|Alta|Muy alta|Esta carta ya tiene dos espacios.|Camiseta|Medias|Botas|Celebración de gol|Apariencia',
    'pt-PT': 'Editor de jogadores|Aplicar|Repor jogador|Cancelar|Fechar|A carregar…|Precisão do pé fraco|Utilização do pé fraco|Aumentar o limite de nível para 100|Abrir o próximo espaço treinável|Espaços de potenciador|Guardado e atualizado|A atualizar o jogador…|Guardado. Repete a sincronização antes de treinar.|Repõe o nível e a experiência anteriores, remove a progressão e os espaços adicionados. As habilidades adicionais aprendidas são mantidas.|O jogador mudou. Volta a abrir o editor.|Termina primeiro o jogo atual.|Esta alteração não é suportada.|O serviço local do jogo não está pronto.|Só esta cópia é alterada. Os dados originais e os potenciadores fixos mantêm-se.|Baixa|Média|Alta|Muito alta|Esta carta já tem dois espaços.|Camisola|Meias|Chuteiras|Celebração de golo|Aspeto',
    'pt-BR': 'Editor de jogadores|Aplicar|Redefinir jogador|Cancelar|Fechar|Carregando…|Precisão do pé ruim|Uso do pé ruim|Aumentar o limite de nível para 100|Abrir o próximo espaço treinável|Espaços de impulsionador|Salvo e atualizado|Atualizando jogador…|Salvo. Tente sincronizar novamente antes de treinar.|Restaura o nível e a experiência anteriores, remove a progressão e os espaços adicionados. As habilidades adicionais aprendidas são mantidas.|O jogador mudou. Abra o editor novamente.|Encerre primeiro a partida atual.|Esta alteração não é compatível.|O serviço local do jogo não está pronto.|Só esta cópia é alterada. Os dados originais e os impulsionadores fixos permanecem iguais.|Baixa|Média|Alta|Muito alta|Esta carta já tem dois espaços.|Camisa|Meias|Chuteiras|Comemoração de gol|Aparência',
    'ru': 'Редактор игрока|Применить|Сбросить игрока|Отмена|Закрыть|Загрузка…|Точность слабой ноги|Использование слабой ноги|Повысить предел уровня до 100|Открыть следующий обучаемый слот|Слоты усиления|Сохранено и обновлено|Обновление игрока…|Сохранено. Повторите синхронизацию перед тренировкой.|Вернуть уровень и опыт до редактирования, отменить развитие и добавленные слоты. Изученные дополнительные навыки сохранятся.|Данные игрока изменились. Откройте редактор заново.|Сначала завершите текущий матч.|Это изменение не поддерживается.|Локальная служба игры не готова.|Изменяется только этот экземпляр. Исходная карточка и фиксированные усиления сохраняются.|Низкая|Средняя|Высокая|Очень высокая|У карточки уже два слота.|Футболка|Гетры|Бутсы|Празднование гола|Внешность',
    'tr': 'Oyuncu düzenleyici|Uygula|Oyuncuyu sıfırla|İptal|Kapat|Yükleniyor…|Zayıf ayak isabeti|Zayıf ayak kullanımı|Seviye sınırını 100 yap|Sonraki eğitilebilir yuvayı aç|Güçlendirici yuvaları|Kaydedildi ve yenilendi|Oyuncu yenileniyor…|Kaydedildi. Antrenmandan önce eşitlemeyi yeniden deneyin.|Düzenleme öncesi seviye ve deneyimi geri yükler, gelişimi ve eklenen yuvaları kaldırır. Öğrenilen ek beceriler korunur.|Oyuncu değişti. Düzenleyiciyi yeniden açın.|Önce mevcut maçı bitirin.|Bu değişiklik desteklenmiyor.|Yerel oyun hizmeti hazır değil.|Yalnızca bu kopya değişir. Özgün kart verileri ve sabit güçlendiriciler korunur.|Düşük|Orta|Yüksek|Çok yüksek|Bu kartta zaten iki yuva var.|Forma|Çorap|Krampon|Gol sevinci|Görünüm',
    'id': 'Editor pemain|Terapkan|Atur ulang pemain|Batal|Tutup|Memuat…|Akurasi kaki lemah|Penggunaan kaki lemah|Naikkan batas level ke 100|Buka slot booster latihan berikutnya|Slot booster|Disimpan dan diperbarui|Memperbarui pemain…|Disimpan. Coba sinkronisasi lagi sebelum berlatih.|Pulihkan level dan pengalaman sebelum diedit, hapus progresi dan slot tambahan. Keahlian tambahan yang dipelajari tetap disimpan.|Data pemain berubah. Buka kembali editor.|Selesaikan pertandingan saat ini dahulu.|Perubahan ini tidak didukung.|Layanan permainan lokal belum siap.|Hanya salinan ini yang diubah. Data kartu asli dan booster tetap tidak berubah.|Rendah|Sedang|Tinggi|Sangat tinggi|Kartu ini sudah memiliki dua slot.|Jersey|Kaus kaki|Sepatu|Selebrasi gol|Penampilan',
    'th': 'ตัวแก้ไขนักเตะ|นำไปใช้|รีเซ็ตนักเตะ|ยกเลิก|ปิด|กำลังโหลด…|ความแม่นยำเท้าข้างไม่ถนัด|การใช้เท้าข้างไม่ถนัด|เพิ่มขีดจำกัดเลเวลเป็น 100|ปลดล็อกช่องบูสเตอร์ฝึกถัดไป|ช่องบูสเตอร์|บันทึกและอัปเดตแล้ว|กำลังอัปเดตนักเตะ…|บันทึกแล้ว โปรดลองซิงค์อีกครั้งก่อนฝึก|คืนเลเวลและค่าประสบการณ์ก่อนแก้ไข ยกเลิกการพัฒนาและช่องที่เพิ่ม ทักษะเสริมที่ฝึกไว้จะคงอยู่|ข้อมูลนักเตะเปลี่ยนแล้ว โปรดเปิดตัวแก้ไขอีกครั้ง|โปรดจบการแข่งขันปัจจุบันก่อน|ไม่รองรับการเปลี่ยนแปลงนี้|บริการเกมภายในยังไม่พร้อม|เปลี่ยนเฉพาะสำเนานี้ ข้อมูลการ์ดเดิมและบูสเตอร์ถาวรไม่เปลี่ยน|ต่ำ|ปานกลาง|สูง|สูงมาก|การ์ดนี้มีช่องบูสเตอร์สองช่องแล้ว|เสื้อ|ถุงเท้า|รองเท้า|ท่าดีใจหลังทำประตู|รูปลักษณ์',
    'ar': 'محرر اللاعبين|تطبيق|إعادة تعيين اللاعب|إلغاء|إغلاق|جارٍ التحميل…|دقة القدم الضعيفة|استخدام القدم الضعيفة|رفع الحد الأقصى للمستوى إلى 100|فتح خانة تعزيز قابلة للتدريب|خانات التعزيز|تم الحفظ والتحديث|جارٍ تحديث اللاعب…|تم الحفظ. أعد محاولة المزامنة قبل التدريب.|استعادة المستوى والخبرة قبل التعديل وإلغاء التطوير والخانات المضافة. تُحفظ المهارات الإضافية المكتسبة.|تغيرت بيانات اللاعب. أعد فتح المحرر.|أنهِ المباراة الحالية أولاً.|هذا التغيير غير مدعوم.|خدمة اللعبة المحلية ليست جاهزة.|يتغير هذا النسخ المملوك فقط. تبقى بيانات البطاقة الأصلية والتعزيزات الثابتة كما هي.|منخفض|متوسط|عالٍ|عالٍ جداً|لهذه البطاقة خانتا تعزيز بالفعل.|القميص|الجوارب|الحذاء|احتفال الهدف|المظهر',
}

LANGUAGE_CODES = {'ara': 'ar', 'bra': 'pt-BR', 'chi': 'zh-TW', 'eng': 'en',
                  'fra': 'fr', 'ger': 'de', 'ind': 'id', 'ita': 'it', 'jpn': 'ja',
                  'kor': 'ko', 'mex': 'es-MX', 'por': 'pt-PT', 'rus': 'ru',
                  'spa': 'es', 'tha': 'th', 'tur': 'tr', 'use': 'en-US', 'zha': 'zh-CN'}


def normalize(language):
    value = str(language or '').strip().replace('_', '-').lower()
    if value.startswith('dt261-'):
        value = value[6:].split('-')[0]
    if value in LANGUAGE_CODES:
        return LANGUAGE_CODES[value]
    aliases = {'zh': 'zh-CN', 'zh-cn': 'zh-CN', 'zh-hans': 'zh-CN',
               'zh-tw': 'zh-TW', 'zh-hant': 'zh-TW', 'pt': 'pt-PT',
               'pt-pt': 'pt-PT', 'pt-br': 'pt-BR', 'es-mx': 'es-MX', 'en-us': 'en-US'}
    if value in aliases:
        return aliases[value]
    return value if value in _ROWS else 'en'


# Saving and the native refresh acknowledgement are separate states. The
# success toast confirms the save without instructing a second Apply/reopen.
_SAVED_COPY_TEXT = {
    'en': 'Changes saved.', 'zh-CN': '修改已保存。', 'zh-TW': '變更已儲存。',
    'ja': '変更を保存しました。', 'ko': '변경 사항을 저장했습니다.',
    'fr': 'Modifications enregistrées.', 'de': 'Änderungen gespeichert.',
    'it': 'Modifiche salvate.', 'es': 'Cambios guardados.',
    'pt-PT': 'Alterações guardadas.', 'pt-BR': 'Alterações salvas.',
    'ru': 'Изменения сохранены.', 'tr': 'Değişiklikler kaydedildi.',
    'id': 'Perubahan disimpan.', 'th': 'บันทึกการเปลี่ยนแปลงแล้ว', 'ar': 'تم حفظ التغييرات.',
}

_SYNC_ERRORS = {
    'en': 'Saved, but the player could not refresh. Retry, or close and reopen the editor.',
    'zh-CN': '已保存，但球员刷新失败。请重试，或关闭后重新打开编辑器。',
    'zh-TW': '已儲存，但球員更新失敗。請重試，或關閉後重新開啟編輯器。',
    'ja': '保存済みですが、選手を更新できませんでした。再試行するか、エディターを閉じて開き直してください。',
    'ko': '저장했지만 선수 정보를 갱신하지 못했습니다. 다시 시도하거나 편집기를 닫았다가 다시 여세요.',
    'fr': 'Modifications enregistrées, mais le joueur n’a pas pu être actualisé. Réessayez ou fermez puis rouvrez l’éditeur.',
    'de': 'Gespeichert, aber der Spieler konnte nicht aktualisiert werden. Erneut versuchen oder den Editor schließen und wieder öffnen.',
    'it': 'Salvato, ma non è stato possibile aggiornare il giocatore. Riprova oppure chiudi e riapri l’editor.',
    'es': 'Guardado, pero no se pudo actualizar al jugador. Reintenta o cierra y vuelve a abrir el editor.',
    'pt-PT': 'Guardado, mas não foi possível atualizar o jogador. Tenta novamente ou fecha e volta a abrir o editor.',
    'pt-BR': 'Salvo, mas não foi possível atualizar o jogador. Tente novamente ou feche e reabra o editor.',
    'ru': 'Изменения сохранены, но обновить игрока не удалось. Повторите попытку или закройте и снова откройте редактор.',
    'tr': 'Kaydedildi ancak oyuncu yenilenemedi. Yeniden deneyin veya düzenleyiciyi kapatıp tekrar açın.',
    'id': 'Tersimpan, tetapi pemain tidak dapat diperbarui. Coba lagi atau tutup lalu buka kembali editor.',
    'th': 'บันทึกแล้ว แต่อัปเดตนักเตะไม่สำเร็จ โปรดลองอีกครั้ง หรือปิดแล้วเปิดตัวแก้ไขใหม่',
    'ar': 'تم الحفظ، لكن تعذّر تحديث اللاعب. أعد المحاولة أو أغلق المحرر ثم افتحه مجددًا.',
}


_EXTRA = {
    'en': ('Attack style', 'Defence style'),
    'zh-CN': ('进攻风格', '防守风格'),
    'zh-TW': ('進攻風格', '防守風格'),
    'ja': ('攻撃スタイル', '守備スタイル'),
    'ko': ('공격 스타일', '수비 스타일'),
    'fr': ('Style offensif', 'Style défensif'),
    'de': ('Offensivstil', 'Defensivstil'),
    'it': ('Stile offensivo', 'Stile difensivo'),
    'es': ('Estilo ofensivo', 'Estilo defensivo'),
    'pt-PT': ('Estilo ofensivo', 'Estilo defensivo'),
    'pt-BR': ('Estilo ofensivo', 'Estilo defensivo'),
    'ru': ('Стиль атаки', 'Стиль защиты'),
    'tr': ('Hücum stili', 'Savunma stili'),
    'id': ('Gaya serang', 'Gaya bertahan'),
    'th': ('สไตล์รุก', 'สไตล์รับ'),
    'ar': ('أسلوب الهجوم', 'أسلوب الدفاع'),
}


_FLOW = {
    'en': ('Review changes', 'Unsaved changes', 'Discard changes', 'Original official slots'),
    'zh-CN': ('确认修改', '未保存的修改', '放弃修改', '官方原有槽位'),
    'zh-TW': ('確認修改', '尚未儲存的修改', '放棄修改', '官方原有欄位'),
    'ja': ('変更を確認', '未保存の変更', '変更を破棄', '元の公式枠'),
    'ko': ('변경 확인', '저장하지 않은 변경', '변경 취소', '기존 공식 슬롯'),
    'fr': ('Vérifier les modifications', 'Modifications non enregistrées', 'Abandonner les modifications', 'Emplacements d’origine de la carte'),
    'de': ('Änderungen prüfen', 'Ungespeicherte Änderungen', 'Änderungen verwerfen', 'Ursprüngliche Kartenplätze'),
    'it': ('Verifica modifiche', 'Modifiche non salvate', 'Scarta modifiche', 'Slot originali della carta'),
    'es': ('Revisar cambios', 'Cambios sin guardar', 'Descartar cambios', 'Espacios originales de la carta'),
    'pt-PT': ('Rever alterações', 'Alterações por guardar', 'Descartar alterações', 'Espaços originais da carta'),
    'pt-BR': ('Revisar alterações', 'Alterações não salvas', 'Descartar alterações', 'Espaços originais da carta'),
    'ru': ('Проверить изменения', 'Несохранённые изменения', 'Отменить изменения', 'Исходные слоты карточки'),
    'tr': ('Değişiklikleri gözden geçir', 'Kaydedilmemiş değişiklikler', 'Değişiklikleri sil', 'Kartın özgün yuvaları'),
    'id': ('Tinjau perubahan', 'Perubahan belum disimpan', 'Buang perubahan', 'Slot asli kartu'),
    'th': ('ตรวจสอบการเปลี่ยนแปลง', 'การเปลี่ยนแปลงที่ยังไม่บันทึก', 'ละทิ้งการเปลี่ยนแปลง', 'ช่องเดิมของการ์ด'),
    'ar': ('مراجعة التغييرات', 'تغييرات غير محفوظة', 'تجاهل التغييرات', 'خانات البطاقة الأصلية'),
}


_NAVIGATION = {
    'en': ('Training', 'Playing styles', 'Search options', 'No matching options', 'Selecting a playing style saves it immediately.'),
    'zh-CN': ('培养', '比赛风格', '搜索选项', '没有匹配的选项', '选中一项比赛风格后会立即保存。'),
    'zh-TW': ('培養', '比賽風格', '搜尋選項', '沒有符合的選項', '選取比賽風格後會立即儲存。'),
    'ja': ('育成', 'プレースタイル', '候補を検索', '該当する候補がありません', 'プレースタイルは選択するとすぐに保存されます。'),
    'ko': ('육성', '플레이 스타일', '옵션 검색', '일치하는 옵션 없음', '플레이 스타일은 선택하면 바로 저장됩니다.'),
    'fr': ('Entraînement', 'Styles de jeu', 'Rechercher une option', 'Aucun résultat', 'Le style choisi est enregistré immédiatement.'),
    'de': ('Training', 'Spielstile', 'Option suchen', 'Keine Treffer', 'Der gewählte Spielstil wird sofort gespeichert.'),
    'it': ('Allenamento', 'Stili di gioco', 'Cerca opzioni', 'Nessun risultato', 'Lo stile selezionato viene salvato subito.'),
    'es': ('Entrenamiento', 'Estilos de juego', 'Buscar opciones', 'Sin resultados', 'El estilo elegido se guarda al instante.'),
    'pt-PT': ('Treino', 'Estilos de jogo', 'Procurar opções', 'Sem resultados', 'O estilo escolhido é guardado de imediato.'),
    'pt-BR': ('Treino', 'Estilos de jogo', 'Buscar opções', 'Nenhum resultado', 'O estilo escolhido é salvo imediatamente.'),
    'ru': ('Тренировка', 'Стили игры', 'Поиск вариантов', 'Ничего не найдено', 'Выбранный стиль игры сохраняется сразу.'),
    'tr': ('Antrenman', 'Oyun tarzları', 'Seçenek ara', 'Sonuç bulunamadı', 'Seçilen oyun tarzı hemen kaydedilir.'),
    'id': ('Latihan', 'Gaya bermain', 'Cari opsi', 'Tidak ada hasil', 'Gaya bermain langsung disimpan saat dipilih.'),
    'th': ('ฝึกซ้อม', 'สไตล์การเล่น', 'ค้นหาตัวเลือก', 'ไม่พบตัวเลือก', 'สไตล์การเล่นจะถูกบันทึกทันทีที่เลือก'),
    'ar': ('التدريب', 'أساليب اللعب', 'ابحث في الخيارات', 'لا توجد نتائج', 'يُحفظ أسلوب اللعب فور اختياره.'),
}


_WEAK_FOOT = {
    'en': 'Weak foot', 'zh-CN': '弱足', 'zh-TW': '非慣用腳', 'ja': '逆足', 'ko': '약한 발',
    'fr': 'Mauvais pied', 'de': 'Schwacher Fuß', 'it': 'Piede debole', 'es': 'Pierna mala',
    'pt-PT': 'Pé fraco', 'pt-BR': 'Pé fraco', 'ru': 'Слабая нога', 'tr': 'Zayıf ayak',
    'id': 'Kaki lemah', 'th': 'เท้าข้างไม่ถนัด', 'ar': 'القدم الضعيفة',
}


def strings(language):
    lang = normalize(language)
    source = {'en-US': 'en', 'es-MX': 'es'}.get(lang, lang)
    values = [*_ROWS[source].split('|'), *_FLOW[source], *_EXTRA[source], *_NAVIGATION[source], _WEAK_FOOT[source]]
    if len(values) != len(KEYS) or any(not value for value in values):
        raise RuntimeError('incomplete editor translation: ' + lang)
    result = dict(zip(KEYS, values))
    result['saved'] = _SAVED_COPY_TEXT[source]
    result['sync_error'] = _SYNC_ERRORS[source]
    return result


def document():
    """One source for Java's offline/error UI and the Python business reply."""
    languages = set(LANGUAGE_CODES.values()) | {'en'}
    aliases = dict(LANGUAGE_CODES)
    aliases.update({'zh': 'zh-CN', 'zh-hans': 'zh-CN', 'zh-hant': 'zh-TW', 'pt': 'pt-PT'})
    return dict(schema=1, default='en', aliases=aliases,
                strings={language: strings(language) for language in sorted(languages)})
