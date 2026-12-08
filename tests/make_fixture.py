"""Build a synthetic UFADE Chat capture folder (no real messages) for tests.

    python tests/make_fixture.py OUT_DIR [--style imessage|ios|ios26-dark|ipad|whatsapp|both]

``ios`` is iMessage drawn the way iOS really composites it: the chat scrolls
under translucent blurred bars and blue bubbles are shaded by screen position.
``ipad`` is the same chat on an iPad, beside the conversation list.
``ios-dark`` and ``ipad-dark`` are the same in dark mode.
``ios26-dark`` is iOS 26 in dark mode: no solid bars, the chat blurs as it slides
under the title, and the contact's name floats over it in a pill.

Writes ``OUT_DIR/screenshots/<App>/<chat>/`` with overlapping screenshots taken
while "scrolling up" from the newest message, a ``.txt`` SHA-256 next to each PNG
the way UFADE writes them, and ``expected.json`` with the true conversation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

W, H = 1170, 2532
HEADER, FOOTER = 300, 250

CONVO = [
    ("date", "Montag, 3. November"),
    ("left", "Hi! Bist du morgen im Büro?"),
    ("right", "Ja, ab 9 Uhr. Warum?"),
    ("left", "Ich bringe die Unterlagen für die Prüfung mit."),
    ("left", "Und den Schlüssel für das Lager."),
    ("right", "Super, danke dir."),
    ("right", "Can you also send the invoice from October? The total was 1.284,50 EUR."),
    ("left", "Sure, I will email it tonight."),
    ("date", "Dienstag, 4. November"),
    ("left", "Bin unterwegs, Stau auf der A3. Ungefähr 20 Minuten später."),
    ("right", "Kein Problem."),
    ("left", "Danke! Grüße an alle."),
    ("right", "Meeting moved to room 4.12, see you there."),
    ("left", "Okay 👍 on my way"),
    ("right", "Last message in this test chat."),
]


# The same invented conversation in other languages, for OCR tests per
# language (issue #48). Each uses that language's special letters.
CONVOS = {
    "deu": CONVO,
    "fra": [
        ("date", "Lundi 3 novembre"),
        ("left", "Salut ! Tu es au bureau demain ?"),
        ("right", "Oui, à partir de 9 h. Pourquoi ?"),
        ("left", "J'apporte les documents pour la vérification."),
        ("left", "Et la clé de l'entrepôt."),
        ("right", "Très bien, merci."),
        ("right", "Peux-tu aussi envoyer la facture d'octobre ? Le total était de 1 284,50 €."),
        ("left", "Bien sûr, je l'envoie ce soir."),
        ("date", "Mardi 4 novembre"),
        ("left", "Je suis en route, embouteillage sur l'A3. Environ 20 minutes de retard."),
        ("right", "Pas de problème."),
        ("left", "Merci ! Bonne journée à tous."),
        ("right", "La réunion a été déplacée en salle 4.12, à tout à l'heure."),
        ("left", "D'accord 👍 j'arrive"),
        ("right", "Dernier message de cette conversation, reçu à Noël."),
    ],
    "spa": [
        ("date", "Lunes, 3 de noviembre"),
        ("left", "¡Hola! ¿Estás mañana en la oficina?"),
        ("right", "Sí, desde las 9. ¿Por qué?"),
        ("left", "Llevo los documentos para la revisión."),
        ("left", "Y la llave del almacén."),
        ("right", "Genial, gracias."),
        ("right", "¿Puedes enviar también la factura de octubre? El total era 1.284,50 €."),
        ("left", "Claro, te la envío esta noche."),
        ("date", "Martes, 4 de noviembre"),
        ("left", "Voy en camino, atasco en la A3. Unos 20 minutos de retraso."),
        ("right", "No pasa nada."),
        ("left", "¡Gracias! Saludos a todos."),
        ("right", "La reunión se cambió a la sala 4.12, nos vemos allí."),
        ("left", "Vale 👍 ya voy"),
        ("right", "Último mensaje de este chat de prueba, señor Núñez."),
    ],
    "rus": [
        ("date", "Понедельник, 3 ноября"),
        ("left", "Привет! Ты завтра в офисе?"),
        ("right", "Да, с 9 часов. А что?"),
        ("left", "Я принесу документы для проверки."),
        ("left", "И ключ от склада."),
        ("right", "Отлично, спасибо."),
        ("right", "Можешь также прислать счёт за октябрь? Итого было 1 284,50 €."),
        ("left", "Конечно, отправлю сегодня вечером."),
        ("date", "Вторник, 4 ноября"),
        ("left", "Я в пути, пробка на трассе А3. Опоздаю минут на 20."),
        ("right", "Без проблем."),
        ("left", "Спасибо! Всем привет."),
        ("right", "Встречу перенесли в комнату 4.12, увидимся там."),
        ("left", "Хорошо 👍 уже иду"),
        ("right", "Последнее сообщение в этом тестовом чате, ёлка."),
    ],
    "por": [
        ("date", "Segunda-feira, 3 de novembro"),
        ("left", "Olá! Você está no escritório amanhã?"),
        ("right", "Sim, a partir das 9h. Por quê?"),
        ("left", "Levo os documentos para a verificação."),
        ("left", "E a chave do armazém."),
        ("right", "Ótimo, obrigado."),
        ("right", "Pode também enviar a fatura de outubro? O total foi 1.284,50 €."),
        ("left", "Claro, envio hoje à noite."),
        ("date", "Terça-feira, 4 de novembro"),
        ("left", "Estou a caminho, trânsito na A3. Uns 20 minutos de atraso."),
        ("right", "Sem problema."),
        ("left", "Obrigada! Bom dia a todos."),
        ("right", "A reunião passou para a sala 4.12, até já."),
        ("left", "Combinado 👍 já vou"),
        ("right", "Última mensagem desta conversa, com açúcar e limões."),
    ],
    "ita": [
        ("date", "Lunedì 3 novembre"),
        ("left", "Ciao! Sei in ufficio domani?"),
        ("right", "Sì, dalle 9. Perché?"),
        ("left", "Porto i documenti per la verifica."),
        ("left", "E la chiave del magazzino."),
        ("right", "Perfetto, grazie."),
        ("right", "Puoi anche mandare la fattura di ottobre? Il totale era 1.284,50 €."),
        ("left", "Certo, la mando stasera."),
        ("date", "Martedì 4 novembre"),
        ("left", "Sono per strada, c'è traffico sulla A3. Circa 20 minuti di ritardo."),
        ("right", "Nessun problema."),
        ("left", "Grazie! Buona giornata a tutti."),
        ("right", "La riunione è stata spostata nella sala 4.12, a più tardi."),
        ("left", "Va bene 👍 arrivo"),
        ("right", "Ultimo messaggio di questa chat, città e università."),
    ],
    "nld": [
        ("date", "Maandag 3 november"),
        ("left", "Hoi! Ben je morgen op kantoor?"),
        ("right", "Ja, vanaf 9 uur. Hoezo?"),
        ("left", "Ik breng de documenten voor de controle."),
        ("left", "En de sleutel van het magazijn."),
        ("right", "Prima, bedankt."),
        ("right", "Kun je ook de factuur van oktober sturen? Het totaal was € 1.284,50."),
        ("left", "Natuurlijk, ik stuur hem vanavond."),
        ("date", "Dinsdag 4 november"),
        ("left", "Ik ben onderweg, file op de A3. Ongeveer 20 minuten vertraging."),
        ("right", "Geen probleem."),
        ("left", "Bedankt! Fijne dag allemaal."),
        ("right", "De vergadering is verplaatst naar zaal 4.12, tot straks."),
        ("left", "Oké 👍 ik kom eraan"),
        ("right", "Laatste bericht van dit gesprek, over de ruïne en het café."),
    ],
    "ukr": [
        ("date", "Понеділок, 3 листопада"),
        ("left", "Привіт! Ти завтра в офісі?"),
        ("right", "Так, з 9 години. А що?"),
        ("left", "Я принесу документи для перевірки."),
        ("left", "І ключ від складу."),
        ("right", "Чудово, дякую."),
        ("right", "Можеш також надіслати рахунок за жовтень? Разом було 1 284,50 €."),
        ("left", "Звісно, надішлю сьогодні ввечері."),
        ("date", "Вівторок, 4 листопада"),
        ("left", "Я в дорозі, затор на трасі А3. Запізнюся хвилин на 20."),
        ("right", "Без проблем."),
        ("left", "Дякую! Усім гарного дня."),
        ("right", "Зустріч перенесли до кімнати 4.12, побачимось там."),
        ("left", "Добре 👍 вже йду"),
        ("right", "Останнє повідомлення в цьому тестовому чаті, їжак і ґанок."),
    ],
    "ara": [
        ("date", "الاثنين، 3 نوفمبر"),
        ("left", "مرحبا! هل أنت في المكتب غدا؟"),
        ("right", "نعم، من الساعة 9. لماذا؟"),
        ("left", "سأحضر المستندات للمراجعة."),
        ("left", "ومفتاح المستودع أيضا."),
        ("right", "ممتاز، شكرا."),
        ("right", "هل يمكنك أيضا إرسال فاتورة أكتوبر؟ كان المجموع 1284 دينارا."),
        ("left", "بالتأكيد، سأرسلها هذا المساء."),
        ("date", "الثلاثاء، 4 نوفمبر"),
        ("left", "أنا في الطريق، والطريق مزدحم. سأتأخر حوالي 20 دقيقة."),
        ("right", "لا مشكلة."),
        ("left", "شكرا! يوما سعيدا للجميع."),
        ("right", "تم نقل الاجتماع إلى الغرفة 12، أراك هناك."),
        ("left", "حسنا 👍 أنا قادم"),
        ("right", "آخر رسالة في هذه المحادثة التجريبية."),
    ],
    "heb": [
        ("date", "יום שני, 3 בנובמבר"),
        ("left", "היי! אתה במשרד מחר?"),
        ("right", "כן, משעה 9. למה?"),
        ("left", "אני מביא את המסמכים לבדיקה."),
        ("left", "וגם את המפתח של המחסן."),
        ("right", "מצוין, תודה."),
        ("right", "תוכל לשלוח גם את החשבונית של אוקטובר? הסכום היה 1284 שקלים."),
        ("left", "בטח, אשלח הערב."),
        ("date", "יום שלישי, 4 בנובמבר"),
        ("left", "אני בדרך, יש פקק בכביש. אאחר בערך 20 דקות."),
        ("right", "אין בעיה."),
        ("left", "תודה! יום טוב לכולם."),
        ("right", "הפגישה עברה לחדר 12, נתראה שם."),
        ("left", "בסדר 👍 אני בא"),
        ("right", "ההודעה האחרונה בשיחת הניסיון הזאת."),
    ],
    "hin": [
        ("date", "सोमवार, 3 नवंबर"),
        ("left", "नमस्ते! क्या आप कल ऑफ़िस में हैं?"),
        ("right", "हाँ, 9 बजे से। क्यों?"),
        ("left", "मैं जाँच के लिए दस्तावेज़ लाऊँगा।"),
        ("left", "और गोदाम की चाबी भी।"),
        ("right", "बढ़िया, धन्यवाद।"),
        ("right", "क्या आप अक्टूबर का बिल भी भेज सकते हैं? कुल 1284 रुपये था।"),
        ("left", "ज़रूर, आज शाम भेज दूँगा।"),
        ("date", "मंगलवार, 4 नवंबर"),
        ("left", "मैं रास्ते में हूँ, सड़क पर जाम है। लगभग 20 मिनट देर होगी।"),
        ("right", "कोई बात नहीं।"),
        ("left", "धन्यवाद! सबका दिन शुभ हो।"),
        ("right", "बैठक कमरा 12 में होगी, वहीं मिलते हैं।"),
        ("left", "ठीक है 👍 आ रहा हूँ"),
        ("right", "इस टेस्ट चैट का आख़िरी संदेश।"),
    ],
    "chi_sim": [
        ("date", "11月3日 星期一"),
        ("left", "你好！你明天在办公室吗？"),
        ("right", "在，九点以后。怎么了？"),
        ("left", "我带审核用的文件过来。"),
        ("left", "还有仓库的钥匙。"),
        ("right", "太好了，谢谢。"),
        ("right", "你也能把十月的发票发给我吗？总额是1284元。"),
        ("left", "当然，我今晚发给你。"),
        ("date", "11月4日 星期二"),
        ("left", "我在路上，高速公路堵车了。大概晚到二十分钟。"),
        ("right", "没问题。"),
        ("left", "谢谢！祝大家今天愉快。"),
        ("right", "会议改到十二号会议室了，待会儿见。"),
        ("left", "好的 👍 马上到"),
        ("right", "这是测试聊天的最后一条消息。"),
    ],
    "chi_tra": [
        ("date", "11月3日 星期一"),
        ("left", "你好！你明天在辦公室嗎？"),
        ("right", "在，九點以後。怎麼了？"),
        ("left", "我帶審核用的文件過來。"),
        ("left", "還有倉庫的鑰匙。"),
        ("right", "太好了，謝謝。"),
        ("right", "你也能把十月的發票寄給我嗎？總額是1284元。"),
        ("left", "當然，我今晚寄給你。"),
        ("date", "11月4日 星期二"),
        ("left", "我在路上，高速公路塞車了。大概晚到二十分鐘。"),
        ("right", "沒問題。"),
        ("left", "謝謝！祝大家今天愉快。"),
        ("right", "會議改到十二號會議室了，待會兒見。"),
        ("left", "好的 👍 馬上到"),
        ("right", "這是測試聊天的最後一則訊息。"),
    ],
    "jpn": [
        ("date", "11月3日（月）"),
        ("left", "こんにちは！明日はオフィスにいますか？"),
        ("right", "はい、9時からいます。どうしてですか？"),
        ("left", "確認用の書類を持っていきます。"),
        ("left", "それと倉庫の鍵も。"),
        ("right", "いいですね、ありがとう。"),
        ("right", "10月の請求書も送ってもらえますか？合計は1284円でした。"),
        ("left", "もちろん、今夜送ります。"),
        ("date", "11月4日（火）"),
        ("left", "今向かっています。高速道路が渋滞で、20分ほど遅れます。"),
        ("right", "大丈夫です。"),
        ("left", "ありがとう！皆さん良い一日を。"),
        ("right", "会議は12号室に変更になりました。後ほど。"),
        ("left", "了解 👍 すぐ行きます"),
        ("right", "このテスト用チャットの最後のメッセージです。"),
    ],
    "kor": [
        ("date", "11월 3일 월요일"),
        ("left", "안녕하세요! 내일 사무실에 계세요?"),
        ("right", "네, 9시부터 있어요. 왜요?"),
        ("left", "검토할 서류를 가져갈게요."),
        ("left", "창고 열쇠도요."),
        ("right", "좋아요, 고마워요."),
        ("right", "10월 청구서도 보내 줄 수 있어요? 합계는 1284원이었어요."),
        ("left", "물론이죠, 오늘 저녁에 보낼게요."),
        ("date", "11월 4일 화요일"),
        ("left", "가는 중이에요. 도로가 막혀서 20분쯤 늦을 것 같아요."),
        ("right", "괜찮아요."),
        ("left", "고마워요! 모두 좋은 하루 보내세요."),
        ("right", "회의는 12호실로 옮겼어요. 이따 봐요."),
        ("left", "알겠어요 👍 지금 가요"),
        ("right", "이 테스트 채팅의 마지막 메시지입니다."),
    ],
}


# Fonts for scripts DejaVu Sans does not cover: (file names to try, index in a .ttc collection).
# DejaVu Sans covers Latin, Cyrillic, Arabic and Hebrew, with digits and punctuation.
_CJK = ("NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
SCRIPT_FONTS = {
    "hin": (("NotoSansDevanagari-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"), 0),
    "jpn": (_CJK, 0),
    "kor": (_CJK, 1),
    "chi_sim": (_CJK, 2),
    "chi_tra": (_CJK, 3),
}


RTL = {"ara", "heb"}  # written right to left


def font(size, language="deu"):
    if language in SCRIPT_FONTS:
        names, index = SCRIPT_FONTS[language]
        for name in names:
            try:
                return ImageFont.truetype(name, size, index=index)
            except OSError:
                continue
        raise OSError(f"no font for {language!r} installed (tried {', '.join(names)})")
    for name in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "arial.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def has_font(language: str) -> bool:
    """Whether a font that can draw ``language``'s test chat is installed."""
    try:
        font(20, language)
    except OSError:
        return False
    return True


def wrap(draw, text, f, maxw):
    """Break ``text`` into lines no wider than ``maxw``: at spaces, and inside a
    word only where it is wider than a line on its own (Chinese and Japanese
    are written without spaces)."""
    lines, cur = [], ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if draw.textlength(t, font=f) <= maxw:
            cur = t
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in word:
            if cur and draw.textlength(cur + ch, font=f) > maxw:
                lines.append(cur)
                cur = ""
            cur += ch
    lines.append(cur)
    return lines


def render_chat(style, rounds=1, pictures=False, ghost=False, photo=False, long=False, language="deu"):
    """Draw the whole chat as one tall image. With rounds > 1 the conversation
    repeats, each round numbered so no two messages look the same. With
    ``pictures`` an animated picture (a GIF) follows the fourth message of each
    round; its box is in ``tall.info["pictures"]`` (see paint_frames). With
    ``long`` a message taller than the screen follows the tenth; its top and
    bottom row are in ``tall.info["long"]``."""
    base = CONVOS[language]
    convo = [(k, t if r == 0 else f"{t} [{r + 1}]") for r in range(rounds) for k, t in base]
    if ghost:  # an empty stretch where something shows up in one screenshot only (see make)
        convo = convo[:7] + [("space", "")] + convo[7:]
    if pictures:
        convo = [x for r in range(rounds) for x in
                 convo[r * len(CONVO):r * len(CONVO) + 4] + [("picture", "")] + convo[r * len(CONVO) + 4:(r + 1) * len(CONVO)]]
    if photo:  # a tall still photo sent by the right-hand party, nearly as tall as the screen
        convo = convo[:10] + [("photo", "")] + convo[10:]
    if long:
        things = ["Akten", "Schlüssel", "Rechnung", "Laptop", "Ordner", "Kabel", "Belege", "Kamera", "Stempel"]
        text = " ".join(f"{i}. {things[i % 9]} {'liegt im Lager' if i % 2 else 'ist im Büro, Raum ' + str(i * 7)}."
                        for i in range(1, 49))
        convo = convo[:10] + [("left", text)] + convo[10:]
    long_box = None
    bubbles = []  # (top, bottom, side, text) of every message bubble, for captions
    boxes = []
    ghost_box = None
    wa = style == "whatsapp"
    dark = style.endswith("-dark")
    bg = (239, 234, 226) if wa else (0, 0, 0) if dark else (255, 255, 255)
    col = {"left": (255, 255, 255) if wa else (38, 38, 41) if dark else (233, 233, 235),
           "right": (217, 253, 211) if wa else (10, 132, 255)}
    fg = {"left": (17, 27, 33) if wa else (255, 255, 255) if dark else (0, 0, 0),
          "right": (17, 27, 33) if wa else (255, 255, 255)}
    meta_fg = (142, 142, 147) if dark else (102, 102, 110)
    f, fs = font(51, language), font(36, language)
    tall = Image.new("RGB", (W, 6000 * rounds + (3000 if long else 0)), bg)
    d = ImageDraw.Draw(tall)
    y, prev, expected = 40, None, []
    minute = 9 * 60 + 2
    for kind, text in convo:
        if kind == "date":
            y += 40
            tw = d.textlength(text, font=fs)
            if wa:
                d.rounded_rectangle(((W - tw) / 2 - 24, y - 8, (W + tw) / 2 + 24, y + 56), 20, fill=(255, 255, 255))
            d.text(((W - tw) / 2, y), text, font=fs, fill=meta_fg)
            expected.append({"side": "center", "text": text})
            y += 90
            prev = None
            continue
        if kind == "photo":
            import numpy as np
            y += 34
            ph, pw = int(H * 0.95), int(W * 0.62)
            rng = np.random.default_rng(7)
            yy, xx = np.mgrid[0:ph, 0:pw] / max(ph, pw)
            a = np.zeros((ph, pw, 3))
            for k in range(14):  # a landscape of soft colour patches, the same in every screenshot
                cy, cx, r = rng.random(3) * [1, 1, 0.3] + [0, 0, 0.08]
                a += np.exp(-((yy - cy) ** 2 + (xx - cx) ** 2) / r ** 2)[..., None] * np.array(GIF_COLOURS[k % 6])
            a = a / a.max() * 200 + 20 + (rng.random((ph, pw, 1)) < 0.35) * rng.normal(0, 14, (ph, pw, 1))
            m = Image.new("L", (pw, ph), 0)
            ImageDraw.Draw(m).rounded_rectangle((0, 0, pw - 1, ph - 1), 40, fill=255)
            tall.paste(Image.fromarray(a.clip(0, 255).astype("uint8")), (W - 40 - pw, y), m)
            y += ph
            prev = None
            continue
        if kind == "space":
            y += 34
            ghost_box = (40, y + 40, 40 + int(W * 0.45), y + 160)
            y += 240
            prev = None
            continue
        if kind == "picture":  # drawn per screenshot by paint_frames; not a message the tool lists
            # sent by the left-hand party; the bubble that follows sits as close as iOS puts it
            y += 34
            boxes.append((40, y, 40 + int(W * 0.6), y + 560))
            y += 560
            prev = "left"
            continue
        y += 8 if prev == kind else 34
        lines = wrap(d, text, f, W * 0.62)
        tw = max(d.textlength(l, font=f) for l in lines)
        stamp = f"{minute // 60:02d}:{minute % 60:02d}"
        minute += 3
        bw = tw + 72 + (150 if wa else 0)
        bh = len(lines) * 62 + 52
        x0 = 40 if kind == "left" else W - 40 - bw
        d.rounded_rectangle((x0, y, x0 + bw, y + bh), 48, fill=col[kind])
        for i, l in enumerate(lines):  # right-to-left lines start at the bubble's right edge, as on iOS
            lx = x0 + bw - 36 - (150 if wa else 0) - d.textlength(l, font=f) if language in RTL else x0 + 36
            d.text((lx, y + 22 + i * 62), l, font=f, fill=fg[kind])
        if wa:
            d.text((x0 + bw - 130, y + bh - 56), stamp, font=fs, fill=(102, 119, 129))
        said = " ".join(text.split())  # as written: lines broken inside a word are not joined with a space
        expected.append({"side": kind, "text": said, "time": stamp if wa else None})
        bubbles.append((y, y + bh, kind, said))
        if bh > H:
            long_box = (y, y + bh)
        y += bh
        prev = kind
    tall = tall.crop((0, 0, W, y + 60))
    tall.info["pictures"] = boxes
    tall.info["bubbles"] = bubbles
    if ghost:
        tall.info["ghost"] = ghost_box
    if long:
        tall.info["long"] = long_box
    paint_frames(tall, 0)
    return tall, expected, bg


GIF_COLOURS = [(220, 60, 60), (60, 200, 80), (70, 90, 230), (230, 200, 60), (200, 80, 200), (60, 200, 200)]


def paint_frames(tall, frame):
    """Draw frame ``frame`` of each animated picture: soft colour patches with
    grain, different in every frame, the way a GIF looks different from one
    screenshot to the next."""
    import numpy as np
    for n, (x0, y0, x1, y1) in enumerate(tall.info.get("pictures", [])):
        rng = np.random.default_rng(1000 * n + frame)
        h, w = y1 - y0, x1 - x0
        yy, xx = np.mgrid[0:h, 0:w] / max(h, w)
        a = np.zeros((h, w, 3))
        order = rng.permutation(len(GIF_COLOURS))  # at least four different colours in every frame
        for k in range(6):
            cy, cx, r = rng.random(3) * [1, 1, 0.4] + [0, 0, 0.1]
            a += np.exp(-((yy - cy) ** 2 + (xx - cx) ** 2) / r ** 2)[..., None] * np.array(GIF_COLOURS[order[k % 4]])
        a = a / a.max() * 190 + 20
        grain = rng.random((h, w, 1)) < 0.35  # real GIF frames: grain or detail on about a third of pixels
        a += grain * rng.normal(0, 14, (h, w, 1))
        # a flat patch, as cartoon GIFs have, in a different place in every frame
        py, px = int(rng.uniform(0.1, 0.7) * h), int(rng.uniform(0.05, 0.5) * w)
        a[py:py + h // 6, px:px + w // 3] = GIF_COLOURS[order[0]]
        pic = Image.fromarray(a.clip(0, 255).astype("uint8"))
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), 40, fill=255)
        tall.paste(pic, (x0, y0), m)


def _ios_screen(tall, top, bg, clock, title, gradient, dark=False):
    """Like real iOS Messages: the chat runs under translucent, blurred bars,
    and blue bubbles are shaded by their position on the screen."""
    img = Image.new("RGB", (W, H), bg)
    src_top = top - HEADER
    win = tall.crop((0, max(src_top, 0), W, min(src_top + H, tall.height)))
    img.paste(win, (0, max(-src_top, 0)))
    if gradient:
        import numpy as np
        a = np.asarray(img).astype(np.int16)
        blue = (np.abs(a - np.array([10, 132, 255])).sum(axis=2) < 40)
        ys = np.arange(H)[:, None].repeat(W, axis=1) / H
        grad = np.stack([10 + 110 * ys, 132 - 70 * ys, 255 - 20 * ys], axis=2)
        a[blue] = grad[blue]
        img = Image.fromarray(a.clip(0, 255).astype("uint8"))
    for y0, y1 in ((0, HEADER), (H - FOOTER, H)):
        region = img.crop((0, y0, W, y1)).filter(ImageFilter.GaussianBlur(30))
        bar = (28, 28, 30) if dark else (247, 247, 247)
        img.paste(Image.blend(region, Image.new("RGB", region.size, bar), 0.8), (0, y0))
    d = ImageDraw.Draw(img)
    ink = (255, 255, 255) if dark else (0, 0, 0)
    d.text((80, 50), clock, font=font(48), fill=ink)
    tw = d.textlength(title, font=font(54))
    d.text(((W - tw) / 2, 190), title, font=font(54), fill=ink)
    d.rounded_rectangle((120, H - FOOTER + 40, W - 120, H - FOOTER + 140), 50, width=3,
                        outline=(60, 60, 64) if dark else (200, 200, 200), fill=(28, 28, 30) if dark else (255, 255, 255))
    return img


def _spring(img, bg, amp, phase):
    """Bubbles caught while the chat is still settling after a scroll: each
    block of content (between empty rows) sits up to ``amp`` pixels away from
    its resting place, by an amount that changes slowly down the screen."""
    import numpy as np
    a = np.asarray(img)
    blank = (a == np.array(bg, np.uint8)).all(axis=2).all(axis=1)
    out = Image.new("RGB", img.size, bg)
    y, h = 0, a.shape[0]
    while y < h:
        if blank[y]:
            y += 1
            continue
        y1 = y
        while y1 < h and not blank[y1]:
            y1 += 1
        dy = int(round(amp * np.sin(2 * np.pi * (y + y1) / 2 / 1400 + phase)))
        out.paste(img.crop((0, y, img.width, y1)), (0, y + dy))
        y = y1
    return out


def _ios26_screen(tall, top, bg, clock, title, dark=True, spring=None):
    """iOS 26 Messages: no solid bars. The chat runs to both edges of the
    screen; near the top and bottom it fades into a soft blur, and floating
    controls (back button, contact picture and name pill, input field) are
    drawn over it in fixed places, partly over chat that is still readable.
    ``spring`` = (amp, phase) shows bubbles not yet settled after a scroll."""
    import numpy as np
    img = Image.new("RGB", (W, H), bg)
    src_top = top - HEADER
    win = tall.crop((0, max(src_top, 0), W, min(src_top + H, tall.height)))
    img.paste(win, (0, max(-src_top, 0)))
    if spring:
        img = _spring(img, bg, *spring)
    sharp = np.asarray(img).astype(np.float32)
    soft = np.asarray(img.filter(ImageFilter.GaussianBlur(14))).astype(np.float32) * 0.55
    ramp = np.zeros(H, np.float32)  # 1 = fully blurred, 0 = untouched
    ramp[:TOP_FADE] = np.linspace(1, 0, TOP_FADE) ** 1.5
    ramp[H - BOTTOM_FADE:] = np.linspace(0, 1, BOTTOM_FADE) ** 1.5
    a = sharp * (1 - ramp[:, None, None]) + soft * ramp[:, None, None]
    img = Image.fromarray(a.clip(0, 255).astype("uint8"))
    d = ImageDraw.Draw(img)
    ink = (255, 255, 255) if dark else (0, 0, 0)
    glass = (44, 44, 48) if dark else (238, 238, 240)
    d.text((110, 45), clock, font=font(48), fill=ink)
    d.ellipse((40, 115, 140, 215), fill=glass)  # back
    d.ellipse((W - 140, 115, W - 40, 215), fill=glass)  # video call
    d.ellipse((W / 2 - 60, 115, W / 2 + 60, 235), fill=(70, 50, 120))  # contact picture
    tw = d.textlength(title, font=font(44))
    d.rounded_rectangle((W / 2 - tw / 2 - 40, PILL_TOP, W / 2 + tw / 2 + 40, PILL_BOTTOM), 40,
                        fill=glass, outline=(70, 70, 76) if dark else (215, 215, 220), width=2)
    d.text((W / 2 - tw / 2, PILL_TOP + 12), title, font=font(44), fill=ink)
    d.ellipse((50, H - 170, 150, H - 70), fill=glass)  # plus
    d.rounded_rectangle((180, H - 170, W - 60, H - 70), 50, fill=glass)  # input field
    return img


# iOS 26 layout (see _ios26_screen): where the blur fades out, and the name pill,
# whose lower edge reaches just past the end of the blur
TOP_FADE, BOTTOM_FADE = 420, 300
PILL_TOP, PILL_BOTTOM = 250, 345

IPAD_W, IPAD_H, LIST_W = 1640, 2360, 470


def _ipad_screen(tall, top, bg, clock, title, subpixel=0.0, list_tint=0, dark=False):
    """iPad Messages in portrait: the conversation list stays on the left while
    the chat pane on the right scrolls. The status bar spans the full width.
    ``subpixel`` redraws the chat as if scrolling stopped between two pixels."""
    chat = _ios_screen(tall, top, bg, "", title, gradient=True, dark=dark)
    if subpixel:
        body = chat.crop((0, HEADER, W, H - FOOTER))
        body = body.transform(body.size, Image.AFFINE, (1, 0, 0, 0, 1, subpixel), resample=Image.BILINEAR)
        chat.paste(body, (0, HEADER))
    pane = Image.new("RGB", (W, IPAD_H), bg)
    pane.paste(chat.crop((0, 0, W, IPAD_H - FOOTER)), (0, 0))
    pane.paste(chat.crop((0, H - FOOTER, W, H)), (0, IPAD_H - FOOTER))
    # the list is not perfectly still either: its material shifts shade a little from shot to shot
    img = Image.new("RGB", (IPAD_W, IPAD_H), (28 + list_tint,) * 3 if dark else (255 - list_tint,) * 3)
    img.paste(pane, (LIST_W, 0))
    d = ImageDraw.Draw(img)
    ink = (255, 255, 255) if dark else (0, 0, 0)
    d.text((40, 30), clock, font=font(40), fill=ink)
    d.text((40, 190), "Messages", font=font(64), fill=ink)
    for i, (name, preview) in enumerate([(title, "Last message in this test chat."), ("Alex", "See you tomorrow"),
                                         ("Sam", "Thanks!"), ("Pat", "Call me back"), ("Jo", "On my way")]):
        y = 320 + i * 170
        if i == 0:  # the open conversation is highlighted
            d.rounded_rectangle((16, y - 10, LIST_W - 16, y + 150), 24, fill=(10, 132, 255))
        c = (255, 255, 255) if i == 0 else ink
        d.text((48, y + 10), name, font=font(44), fill=c)
        d.text((48, y + 75), preview[:18], font=font(34), fill=c if i == 0 else (142, 142, 147) if dark else (120, 120, 128))
    line = (56 + list_tint,) * 3 if dark else (210 - list_tint, 210 - list_tint, 214 - list_tint)
    d.line((LIST_W - 1, 0, LIST_W - 1, IPAD_H), fill=line, width=2)
    return img


def screen(tall, top, bg, clock, title, style, subpixel=0.0, list_tint=0, spring=None):
    dark = style.endswith("-dark")
    if style.startswith("ipad"):
        return _ipad_screen(tall, top, bg, clock, title, subpixel, list_tint, dark)
    if style.startswith("ios26"):
        return _ios26_screen(tall, top, bg, clock, title, dark, spring)
    if style.startswith("ios"):
        return _ios_screen(tall, top, bg, clock, title, gradient=True, dark=dark)
    img = Image.new("RGB", (W, H), bg)
    if style == "whatsapp":  # wallpaper fixed to the screen, not the chat
        dd = ImageDraw.Draw(img)
        for yy in range(HEADER, H - FOOTER, 90):
            for xx in range(30, W, 120):
                dd.ellipse((xx, yy, xx + 6, yy + 6), fill=(226, 219, 207))
    ch = H - HEADER - FOOTER
    window = tall.crop((0, top, W, top + ch))
    if style == "whatsapp":  # paste only non-background pixels so the wallpaper shows through
        plain = Image.new("RGB", window.size, bg)
        mask = ImageChops.difference(window, plain).convert("L").point(lambda v: 255 if v > 0 else 0)
        img.paste(window, (0, HEADER), mask)
    else:
        img.paste(window, (0, HEADER))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, HEADER), fill=(247, 247, 247))
    d.text((80, 50), clock, font=font(48), fill=(0, 0, 0))
    tw = d.textlength(title, font=font(54))
    d.text(((W - tw) / 2, 190), title, font=font(54), fill=(0, 0, 0))
    d.line((0, HEADER - 1, W, HEADER - 1), fill=(200, 200, 200), width=2)
    d.rectangle((0, H - FOOTER, W, H), fill=(247, 247, 247))
    d.rounded_rectangle((120, H - FOOTER + 40, W - 120, H - FOOTER + 140), 50, outline=(200, 200, 200), width=3, fill=(255, 255, 255))
    return img


DEVICE = {"id": "5a2b6f0e-1c3d-5e4f-8a9b-0c1d2e3f4a5b", "serial": "TESTSERIAL01", "model": "iPad13,18",
          "device_type": "iPad", "manufacturer": "Apple", "os_name": "iPadOS", "os_version": "26.1"}


def case_record(file_name: str, size: int, digest: str, start: str, end: str, device: dict,
                app: str, chat: str, direction: str = "up", tool: str = "UFADE", version: str = "test",
                caption: str | None = None, caption_file: str = "kb:screenshot-1") -> dict:
    """A <name>.case.json in the shape UFADE and ALEX write: a CASE/UCO @graph
    with the acquisition, the configured tool, the file and its hash, the
    device and its operating system, and (newer UFADE versions, ``caption``) an
    annotation with the accessibility caption of the focused element, pointing
    to the file record ``caption_file``. Invented values only."""
    org = "kb:organization-test-" + device["manufacturer"]
    graph = [
        {"@id": "kb:investigativeaction-1", "@type": "case-investigation:InvestigativeAction",
         "uco-core:name": "acquired", "uco-core:description": f"{tool} Screenshot",
         "uco-action:startTime": {"@type": "xsd:dateTime", "@value": start},
         "uco-action:endTime": {"@type": "xsd:dateTime", "@value": end},
         "uco-action:object": [{"@id": "kb:device-" + device["id"]}]},
        {"@id": "kb:configuredtool-1", "@type": "uco-tool:ConfiguredTool", "uco-core:name": tool,
         "uco-tool:version": version,
         "uco-configuration:usesConfiguration": {"@type": "uco-configuration:Configuration",
            "uco-configuration:configurationEntry": [
                {"@type": "uco-configuration:ConfigurationEntry", "uco-configuration:itemName": k,
                 "uco-configuration:itemValue": v}
                for k, v in (("ExtractionMethod", "Chat Capture"), ("ExtractionType", "Logical"), ("AppName", app),
                             ("ConversationPartner", chat), ("CaptureDirection", direction))]}},
        {"@id": "kb:screenshot-1", "@type": ["uco-observable:File"], "uco-core:hasFacet": [
            {"@type": "uco-observable:FileFacet", "uco-observable:extension": ".png",
             "uco-observable:fileName": file_name, "uco-observable:isDirectory": False,
             "uco-observable:sizeInBytes": size},
            {"@type": "uco-observable:ContentDataFacet", "uco-observable:hash": [
                {"@type": "uco-types:Hash", "uco-types:hashMethod": "SHA256",
                 "uco-types:hashValue": {"@type": "xsd:hexBinary", "@value": digest}}]}]},
        {"@id": org, "@type": "uco-identity:Organization", "uco-core:name": device["manufacturer"]},
        {"@id": "kb:device-" + device["id"], "@type": "uco-observable:Device", "uco-core:hasFacet": [
            {"@type": "uco-observable:DeviceFacet", "uco-observable:manufacturer": {"@id": org},
             "uco-observable:deviceType": device["device_type"], "uco-observable:model": device["model"],
             "uco-observable:serialNumber": device["serial"]}]},
        {"@id": "kb:operating-system-1", "@type": ["uco-observable:OperatingSystem", "uco-observable:Software"],
         "uco-core:name": device["os_name"],
         "uco-core:hasFacet": {"@type": "uco-observable:SoftwareFacet", "uco-observable:version": device["os_version"]}},
    ]
    if caption is not None:
        graph.insert(4, {"@id": "kb:annotation-1", "@type": "uco-core:Annotation",
                         "uco-core:name": "Accessibility caption of the focused element",
                         "uco-core:statement": caption, "uco-core:object": [{"@id": caption_file}]})
    return {"@context": {"kb": "urn:test:case:kb:"}, "@graph": graph}


def _caption(tall, top: int, ch: int, i: int) -> str | None:
    """The caption of the message nearest the middle of the view [top, top + ch),
    or of a button when no message is wholly in view."""
    whole = [b for b in tall.info["bubbles"] if b[0] >= top + 40 and b[1] <= top + ch - 40]
    if not whole:
        return "Antworten, Taste"  # the focus can rest on a control, not a message
    y0, y1, side, text = min(whole, key=lambda b: abs((b[0] + b[1]) / 2 - (top + ch / 2)))
    return f"{'Your Text Message' if side == 'right' else 'Message'}, {text}, 9:{40 + i} AM"


def make(out: Path, style: str, seed: int = 1, corrupt: bool = True, sidecar: str = "txt",
         device: dict | None = None, chat: str = "Test Kontakt", ghost: bool = False, photo: bool = False,
         long: bool = False, captions: bool = False, language: str = "deu") -> Path:
    """Write a synthetic capture. ``sidecar`` is "txt" (UFADE before 1.0.6),
    "case" (a <name>.case.json only, as ALEX writes) or "both" (as UFADE writes
    from 1.0.6 on). With ``long`` the chat holds a message taller than the
    screen, and the capture skips its top, the way UFADE's focus-based
    scrolling jumps past the start of such a message: the shot before it ends
    above the message, the next one starts inside it, and the two do not
    overlap. With ``captions`` every .case.json but the first holds an
    accessibility caption, as newer UFADE versions write: that of the message
    nearest the middle of the screenshot, in the form iOS uses ("Your Text
    Message, <text>, <time>" for the right-hand side, "Message, <text>, <time>"
    for the left). ``language`` picks the conversation: "deu" (German and
    English, the default), "fra", "spa", "rus", "por", "ita", "nld", "ukr", "ara",
    "heb", "hin", "chi_sim", "chi_tra", "jpn" or "kor" (see CONVOS); the last five
    need their fonts (see SCRIPT_FONTS)."""
    rnd = random.Random(seed)
    app = "WhatsApp" if style == "whatsapp" else "Messages"
    render_style = ("imessage-dark" if style.endswith("-dark")
                    else "imessage" if style in ("ios", "ipad") else style)
    folder = out / "screenshots" / app / chat
    folder.mkdir(parents=True, exist_ok=True)
    ios26 = style.startswith("ios26")
    tall, expected, bg = render_chat(render_style, rounds=2 if ios26 else 1, pictures=ios26, ghost=ghost, photo=photo,
                                     long=long, language=language)
    ch = (IPAD_H if style.startswith("ipad") else H) - HEADER - FOOTER
    tops, t = [], tall.height - ch
    ly0 = tall.info["long"][0] if long else None
    while True:  # UFADE "Up": start at the newest message, scroll towards older ones
        if ly0 is not None and t <= ly0 < t + ch:  # this view would show the long message's top
            tops.append(ly0 + 40)                   # instead: one inside the message,
            t = ly0 - ch - 20                       # then one ending just above it
            ly0 = None
        tops.append(max(t, 0))
        if t <= 0:
            break
        t -= rnd.randint(int(ch * 0.3), int(ch * 0.55))
    # ``ghost``: a bubble-like patch in one screenshot only, in a stretch of the
    # chat that another screenshot shows too (like a frame of an animated
    # sticker, or a typing indicator). It is not in expected.json.
    ghost_shot = None
    if ghost:
        gx0, gy0, gx1, gy1 = tall.info["ghost"]
        showing = [i for i, top in enumerate(tops) if top + 20 <= gy0 and gy1 + 20 <= top + ch]
        assert len(showing) >= 2, "the ghost's stretch must be in at least two screenshots"
        ghost_shot = showing[0]
    when = datetime(2026, 11, 12, 14, 30, 5)
    started = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    last, n = None, 0
    for i, top in enumerate(tops):
        clock = "9:41" if i < len(tops) // 2 else "9:42"
        sub = rnd.choice([0.25, 0.5, 0.75]) if style.startswith("ipad") and i else 0.0
        if tall.info.get("pictures"):
            paint_frames(tall, i)  # the GIF has moved on by the time of each shot
        spring = (rnd.uniform(2, 4.5), rnd.uniform(0, 6.28)) if ios26 and i else None  # up to 9 px apart; 8 seen on a real capture
        src = tall
        if i == ghost_shot:
            src = tall.copy()
            ImageDraw.Draw(src).rounded_rectangle(tall.info["ghost"], 48, fill=(120, 120, 128))
        img = screen(src, top, bg, clock, chat, style, sub, list_tint=(i % 3) * 2, spring=spring)
        stamp = when.strftime("%m_%d_%Y_%H_%M_%S")
        n = n + 1 if stamp == last else 0  # UFADE adds _1, _2, ... within the same second
        name = f"{chat}_{stamp}" + (f"_{n}" if n else "")
        last = stamp
        png = folder / f"{name}.png"
        img.save(png)
        digest = hashlib.sha256(png.read_bytes()).hexdigest()
        if corrupt and i == 1:
            digest = "0" * 64  # one deliberately wrong hash
        if sidecar in ("txt", "both"):
            (folder / f"{name}.txt").write_text(digest)
        if sidecar in ("case", "both"):
            record = case_record(png.name, png.stat().st_size, digest, started, when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                 device or DEVICE, app, chat,
                                 caption=_caption(tall, top, ch, i) if captions and i else None)
            (folder / f"{name}.case.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
        when += timedelta(seconds=rnd.choice([0, 1, 1, 2]))
    (out / f"expected_{style}.json").write_text(json.dumps(expected, ensure_ascii=False, indent=1), encoding="utf-8")
    return folder


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--style", choices=["imessage", "ios", "ios-dark", "ios26-dark", "ipad", "ipad-dark", "whatsapp", "both"],
                    default="both")
    a = ap.parse_args()
    for s in (["imessage", "whatsapp"] if a.style == "both" else [a.style]):
        print(make(a.out, s))
