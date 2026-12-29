"""
Recordings with their correct text, used only on this computer to check whether
a new model really makes fewer mistakes for this person.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np

from src.dictation.audio import RATE, load_wav, save_wav

logger = logging.getLogger("locivox.dictation.clips")

KEEP = 40  # per language; the oldest are deleted first

SENTENCES: Dict[str, Tuple[str, ...]] = {
    "english": (
        "Please send me the revised budget before the meeting on Thursday.",
        "The train from Pune was delayed by almost forty minutes this morning.",
        "I will call the electrician and ask him to come after lunch.",
        "Can we move the product review to next week and invite the design team?",
        "She said the results were better than expected, but we still need more data.",
        "Remember to pick up vegetables, milk and bread on your way home.",
    ),
    "hindi": (
        "कृपया मुझे कल सुबह तक पूरी जानकारी भेज दीजिए।",
        "आज बाज़ार में बहुत भीड़ थी इसलिए मुझे देर हो गई।",
        "क्या आप शाम को मेरे साथ चाय पीने चलेंगे?",
        "बच्चों ने बगीचे में नए पौधे लगाए हैं।",
        "मुझे लगता है कि हमें इस काम के लिए और समय चाहिए।",
        "बारिश के कारण आज का खेल रद्द कर दिया गया।",
    ),
    "marathi": (
        "कृपया मला उद्या सकाळपर्यंत सगळी माहिती पाठवा.",
        "आज बाजारात खूप गर्दी होती म्हणून मला उशीर झाला.",
        "संध्याकाळी तुम्ही माझ्याबरोबर चहा प्यायला येणार का?",
        "मुलांनी बागेत नवीन झाडे लावली आहेत.",
        "मला वाटतं की या कामासाठी आपल्याला अजून वेळ हवा आहे.",
        "पावसामुळे आजचा खेळ रद्द करण्यात आला.",
    ),
    "hinglish": (
        "Kal subah meeting hai, please time par aa jana.",
        "Maine report bhej di hai, ek baar check kar lo.",
        "Traffic bahut zyada tha isliye main late ho gaya.",
        "Weekend par movie dekhne ka plan hai kya?",
        "Mera laptop slow chal raha hai, restart karna padega.",
        "Client ko email kar do ki delivery Monday ko hogi.",
    ),
    "minglish": (
        "Udya sakali meeting aahe, please velevar ye.",
        "Mi report pathavla aahe, ekda check kar.",
        "Traffic khup hota mhanun mala late zala.",
        "Weekend la movie baghaycha plan aahe ka?",
        "Maza laptop slow chalto aahe, restart karava lagel.",
        "Client la email kar ki delivery Monday la hoil.",
    ),
    "hindi-latin": (
        "Kripya mujhe kal subah tak poori jaankari bhej dijiye.",
        "Aaj bazaar mein bahut bheed thi isliye mujhe der ho gayi.",
        "Kya aap shaam ko mere saath chai peene chalenge?",
        "Bachchon ne bageeche mein naye paudhe lagaye hain.",
        "Mujhe lagta hai ki hamein is kaam ke liye aur samay chahiye.",
        "Baarish ke kaaran aaj ka khel radd kar diya gaya.",
    ),
    "marathi-latin": (
        "Krupaya mala udya sakalparyant sagli mahiti pathva.",
        "Aaj bajarat khup gardi hoti mhanun mala ushir zala.",
        "Sandhyakali tumhi majhyabarobar chaha pyayla yenar ka?",
        "Mulanni baget navin jhade lavli aahet.",
        "Mala vatta ki ya kamasathi aplyala ajun vel hava aahe.",
        "Pavsamule aajcha khel radd karnyat aala.",
    ),
    "hinglish-devanagari": (
        "कल सुबह meeting है, please time पर आ जाना।",
        "मैंने report भेज दी है, एक बार check कर लो।",
        "Traffic बहुत ज़्यादा था इसलिए मैं late हो गया।",
        "Weekend पर movie देखने का plan है क्या?",
        "मेरा laptop slow चल रहा है, restart करना पड़ेगा।",
        "Client को email कर दो कि delivery Monday को होगी।",
    ),
    "minglish-devanagari": (
        "उद्या सकाळी meeting आहे, please वेळेवर ये.",
        "मी report पाठवला आहे, एकदा check कर.",
        "Traffic खूप होता म्हणून मला late झाला.",
        "Weekend ला movie बघायचा plan आहे का?",
        "माझा laptop slow चालतो आहे, restart करावा लागेल.",
        "Client ला email कर की delivery Monday ला होईल.",
    ),
    "gujarati": (
        "મહેરબાની કરીને મને કાલે સવાર સુધીમાં બધી માહિતી મોકલી આપો.",
        "આજે બજારમાં બહુ ભીડ હતી એટલે મને મોડું થઈ ગયું.",
        "સાંજે તમે મારી સાથે ચા પીવા આવશો?",
        "બાળકોએ બગીચામાં નવા છોડ વાવ્યા છે.",
        "મને લાગે છે કે આ કામ માટે આપણને હજી સમય જોઈએ.",
        "વરસાદને કારણે આજની રમત રદ કરવામાં આવી.",
    ),
    "gujarati-latin": (
        "Kale savare meeting chhe, please time par aavjo.",
        "Aaje bajarma bahu bhid hati etle mane modu thai gayu.",
        "Sanje tame mari sathe cha piva aavsho?",
        "Me report mokli didho chhe, ek var check kari lo.",
        "Mane lage chhe ke aa kam mate aapanne haji samay joie.",
        "Varsadne karane aajni ramat rad karvama aavi.",
    ),
    "kannada": (
        "ದಯವಿಟ್ಟು ನಾಳೆ ಬೆಳಿಗ್ಗೆ ಒಳಗೆ ನನಗೆ ಎಲ್ಲಾ ಮಾಹಿತಿ ಕಳುಹಿಸಿ.",
        "ಇವತ್ತು ಮಾರುಕಟ್ಟೆಯಲ್ಲಿ ತುಂಬಾ ಜನ ಇದ್ದರು, ಅದಕ್ಕೆ ನನಗೆ ತಡವಾಯಿತು.",
        "ಸಂಜೆ ನೀವು ನನ್ನ ಜೊತೆ ಕಾಫಿ ಕುಡಿಯಲು ಬರುತ್ತೀರಾ?",
        "ಮಕ್ಕಳು ತೋಟದಲ್ಲಿ ಹೊಸ ಗಿಡಗಳನ್ನು ನೆಟ್ಟಿದ್ದಾರೆ.",
        "ಈ ಕೆಲಸಕ್ಕೆ ನಮಗೆ ಇನ್ನೂ ಸಮಯ ಬೇಕು ಎಂದು ನನಗೆ ಅನಿಸುತ್ತದೆ.",
        "ಮಳೆಯಿಂದಾಗಿ ಇವತ್ತಿನ ಆಟ ರದ್ದಾಯಿತು.",
    ),
    "kannada-latin": (
        "Naale beligge meeting ide, please time ge banni.",
        "Ivattu maarukatteyalli tumba jana iddaru, adakke nanage tadavayitu.",
        "Sanje neevu nanna jote coffee kudiyalu baruttira?",
        "Naanu report kalisiddini, ondu sala check maadi.",
        "Ee kelasakke namage innu samaya beku endu nanage anisuttade.",
        "Maleyindagi ivattina aata raddayitu.",
    ),
    "tamil": (
        "தயவுசெய்து நாளை காலைக்குள் எனக்கு எல்லா தகவலையும் அனுப்புங்கள்.",
        "இன்று சந்தையில் நிறைய கூட்டம் இருந்தது, அதனால் எனக்கு தாமதமாகிவிட்டது.",
        "மாலையில் என்னோடு காபி குடிக்க வருகிறீர்களா?",
        "குழந்தைகள் தோட்டத்தில் புதிய செடிகளை நட்டார்கள்.",
        "இந்த வேலைக்கு நமக்கு இன்னும் நேரம் வேண்டும் என்று நினைக்கிறேன்.",
        "மழையால் இன்றைய ஆட்டம் ரத்து செய்யப்பட்டது.",
    ),
    "tamil-latin": (
        "Naalaikku kaalaila meeting irukku, please time ku vaanga.",
        "Indru santhaiyil niraiya koottam irunthathu, athanal enakku thaamathamagivittathu.",
        "Maalaiyil ennodu coffee kudikka varugireergala?",
        "Naan report anuppitten, oru thadava check pannunga.",
        "Intha velaikku namakku innum neram vendum endru ninaikkiren.",
        "Mazhaiyal indraiya aattam rathu seyyappattathu.",
    ),
    "bengali": (
        "দয়া করে কাল সকালের মধ্যে আমাকে সব তথ্য পাঠিয়ে দিন।",
        "আজ বাজারে খুব ভিড় ছিল, তাই আমার দেরি হয়ে গেল।",
        "সন্ধ্যায় আপনি কি আমার সঙ্গে চা খেতে আসবেন?",
        "বাচ্চারা বাগানে নতুন গাছ লাগিয়েছে।",
        "আমার মনে হয় এই কাজের জন্য আমাদের আরও সময় লাগবে।",
        "বৃষ্টির জন্য আজকের খেলা বাতিল হয়েছে।",
    ),
    "bengali-latin": (
        "Kal sokale meeting ache, please time e asben.",
        "Aj bajare khub bhir chilo, tai amar deri hoye gelo.",
        "Sondhyay apni ki amar songe cha khete asben?",
        "Ami report pathiye diyechi, ekbar check kore nin.",
        "Amar mone hoy ei kajer jonno amader aro somoy lagbe.",
        "Brishtir jonno ajker khela batil hoyeche.",
    ),
}


@dataclass(frozen=True)
class Clip:
    audio: np.ndarray
    text: str


class ClipStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def add(self, language: str, audio: np.ndarray, text: str) -> None:
        folder = self.root / language
        folder.mkdir(parents=True, exist_ok=True)
        name = str(time.time_ns())
        save_wav(folder / f"{name}.wav", audio)
        (folder / f"{name}.json").write_text(
            json.dumps({"text": text}, ensure_ascii=False), encoding="utf-8"
        )
        for old in sorted(folder.glob("*.wav"))[:-KEEP]:
            old.with_suffix(".json").unlink(missing_ok=True)
            old.unlink()

    def load(self, language: str, newest: int = 12) -> List[Clip]:
        clips = []
        for file in sorted((self.root / language).glob("*.wav"))[-newest:]:
            try:
                text = json.loads(file.with_suffix(".json").read_text(encoding="utf-8"))["text"]
                clips.append(Clip(load_wav(file), text))
            except (OSError, ValueError, KeyError, EOFError) as e:
                logger.warning("Skipping unreadable clip %s: %s", file.name, e)
        return clips

    def count(self, language: str) -> int:
        return len(list((self.root / language).glob("*.wav")))


def realistic(clips: Sequence[np.ndarray], samples: int = 5) -> List[np.ndarray]:
    """
    Join short clips into pieces of about ten seconds. Speed on short clips does
    not predict speed on longer ones, and ten seconds is what the limit is about.
    """
    joined: List[np.ndarray] = []
    pending: List[np.ndarray] = []
    length = 0
    for clip in clips:
        if length and length + len(clip) > 25 * RATE:
            joined.append(np.concatenate(pending))
            pending, length = [], 0
        pending.append(clip)
        length += len(clip)
        if length >= 9 * RATE:
            joined.append(np.concatenate(pending))
            pending, length = [], 0
    if length >= 5 * RATE or (pending and not joined):
        joined.append(np.concatenate(pending))
    return joined[-samples:]
