# -*- coding: utf-8 -*-
"""Сборка аудиоверсии материалов через бесплатный edge-tts.

Пример:
    python make_audio.py --file 01_osnovy_bd.md --voice andrew --samples --player

Скрипт делает из Markdown чистый текст для чтения вслух, режет его на куски,
синтезирует MP3, склеивает дорожки и собирает страницу-плеер.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

# В этом окружении CURL_CA_BUNDLE указывает на несуществующий файл PostgreSQL.
os.environ.pop("CURL_CA_BUNDLE", None)
try:
    import certifi

    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
except Exception:
    pass

import edge_tts
import edge_tts.communicate as edge_comm
import imageio_ffmpeg
from edge_tts.constants import SEC_MS_GEC_VERSION, WSS_HEADERS, WSS_URL
from edge_tts.drm import DRM
from mutagen.mp3 import MP3
from xml.sax.saxutils import escape as xml_escape

import aiohttp

BASE = Path(__file__).resolve().parent
MAT = BASE / "materials"
AUDIO = BASE / "audio"
CACHE = AUDIO / "cache"
TMP = AUDIO / ".tmp"

VOICES = {
    "ava": "en-US-AvaMultilingualNeural",
    "emma": "en-US-EmmaMultilingualNeural",
    "andrew": "en-US-AndrewMultilingualNeural",
    "brian": "en-US-BrianMultilingualNeural",
    "william": "en-AU-WilliamMultilingualNeural",
    "giuseppe": "it-IT-GiuseppeMultilingualNeural",
    "dmitry": "ru-RU-DmitryNeural",
    "svetlana": "ru-RU-SvetlanaNeural",
}

VOICE_LABELS = {
    "ava": "Ава",
    "emma": "Эмма",
    "andrew": "Эндрю",
    "brian": "Брайан",
    "william": "Уильям",
    "giuseppe": "Джузеппе",
    "dmitry": "Дмитрий",
    "svetlana": "Светлана",
}

SAMPLE_VOICES = ["ava", "emma", "andrew", "brian"]
DEFAULT_VOICE = "andrew"

CHAPTER_WORDS = {
    1: "первая",
    2: "вторая",
    3: "третья",
    4: "четвёртая",
    5: "пятая",
    6: "шестая",
    7: "седьмая",
    8: "восьмая",
    9: "девятая",
    10: "десятая",
}

NUMBER_WORDS = {
    1: "один",
    2: "два",
    3: "три",
    4: "четыре",
    5: "пять",
    6: "шесть",
    7: "семь",
    8: "восемь",
    9: "девять",
    10: "десять",
}


def questions_phrase(count: int) -> str:
    word = NUMBER_WORDS.get(count, str(count))
    if count % 10 == 1 and count % 100 != 11:
        noun = "вопрос"
    elif 2 <= count % 10 <= 4 and not (12 <= count % 100 <= 14):
        noun = "вопроса"
    else:
        noun = "вопросов"
    return f"{word} {noun}"

ORDINALS = [
    "Первое",
    "Второе",
    "Третье",
    "Четвёртое",
    "Пятое",
    "Шестое",
    "Седьмое",
    "Восьмое",
    "Девятое",
    "Десятое",
]

# Порядок важен: сначала длинные термины, потом короткие.
TERMS: list[tuple[str, str]] = [
    (r"\bSQL-89\b", "эс кю эл восемьдесят девять"),
    (r"\bSQL-92\b", "эс кю эл девяносто два"),
    (r"\b1НФ\b", "первая нормальная форма"),
    (r"\b2НФ\b", "вторая нормальная форма"),
    (r"\b3НФ\b", "третья нормальная форма"),
    (r"\b4НФ\b", "четвёртая нормальная форма"),
    (r"\b5НФ\b", "пятая нормальная форма"),
    (r"\b6НФ\b", "шестая нормальная форма"),
    (r"\bНФБК\b", "эн эф бэ ка"),
    (r"1\s*…\s*∞", "от одного до бесконечности"),
    (r"0\s*…\s*∞", "от нуля до бесконечности"),
    (r"\b1\s*…\s*N\b", "от одного до эн"),
    (r"\bER-моделью\b", "и эр моделью"),
    (r"\bER-моделей\b", "и эр моделей"),
    (r"\bER-модели\b", "и эр модели"),
    (r"\bER-модель\b", "и эр модель"),
    (r"\bER-диаграмм", "и эр диаграмм"),
    (r"\bER\b", "и эр"),
    (r"\bCASE-средствами\b", "кейс средствами"),
    (r"\bCASE-средства\b", "кейс средства"),
    (r"\bCASE-средств\b", "кейс средств"),
    (r"\bCASE\b", "кейс"),
    (r"\bCODASYL\b", "кодасил"),
    (r"\bDBTG\b", "дэ бэ тэ гэ"),
    (r"\bDBI\b", "ди би ай"),
    (r"\bM:N\b", "многие ко многим"),
    (r"\b1:М\b", "один ко многим"),
    (r"\bМ:1\b", "многие к одному"),
    (r"\bМ:М\b", "многие ко многим"),
    (r"\b1:1\b", "один к одному"),
    (r"\bАИС\b", "а ис"),
    (r"\bАСУ\b", "а эс у"),
    (r"\bЭВМ\b", "э вэ эм"),
    (r"\bООП\b", "о о п"),
    (r"\bASP\.NET\b", "эй эс пи дот нет"),
    (r"\bADO\.NET\b", "адо дот нет"),
    (r"\s*\.NET\b", " дот нет"),
    (r"\bEntity Framework\b", "энтити фреймворк"),
    (r"\bSQLAlchemy\b", "эс кю эл алхимия"),
    (r"\bSQL Server\b", "эс кю эл сервер"),
    (r"\bSQL\b", "эс кю эл"),
    (r"\bAPEX\b", "апекс"),
    (r"\bPostgreSQL\b", "постгрес"),
    (r"\bMySQL\b", "май эс кю эл"),
    (r"\bSQLite\b", "эс кю лайт"),
    (r"\bMongoDB\b", "монго ди би"),
    (r"\bNoSQL\b", "ноу эс кю эл"),
    (r"\bMS Access\b", "эм эс аксесс"),
    (r"\bRead Uncommitted\b", "рид анкоммитед"),
    (r"\bRead Committed\b", "рид коммитед"),
    (r"\bRepeatable Read\b", "рипитэбл рид"),
    (r"\bSerializable\b", "сериалайзэбл"),
    (r"\bDjango\b", "джанго"),
    (r"\bLaravel\b", "ларавел"),
    (r"\bHibernate\b", "хибернейт"),
    (r"\bSpring\b", "спринг"),
    (r"\bPython\b", "пайтон"),
    (r"\bJava\b", "джава"),
    (r"\bpsycopg2\b", "пси коп джи два"),
    (r"\bMoodle\b", "мудл"),
    (r"\bMicrosoft\b", "майкрософт"),
    (r"\bOracle\b", "оракл"),
    (r"\bAccess\b", "аксесс"),
    (r"\bdeadlock\b", "дедлок"),
    (r"\bC\+\+", "си плюс плюс"),
    (r"\bC#", "си шарп"),
    (r"\b1[СC]\b", "один эс"),
    (r"\s*\(БнД\)", ""),
    (r"\bБнД\b", "банк данных"),
    (r"\bСУБД\b", "субд"),
    (r"\bБД\b", "бэ дэ"),
    (r"\bИС\b", "и эс"),
    (r"\bПК\b", "пэ ка"),
    (r"\bОС\b", "о эс"),
    (r"\bЛВС\b", "эл вэ эс"),
    (r"\bHTTPS\b", "аш ти ти пи эс"),
    (r"\bHTML\b", "эйч ти эм эл"),
    (r"\bAPI\b", "а пи ай"),
    (r"\bREST\b", "рест"),
    (r"\bgRPC\b", "джи ар пи си"),
    (r"\bODBC\b", "о ди би си"),
    (r"\bJDBC\b", "джей ди би си"),
    (r"\bOLE DB\b", "оу эл и ди би"),
    (r"\bORM\b", "о эр эм"),
    (r"\bACID\b", "асид"),
    (r"\bOLTP\b", "о эл ти пи"),
    (r"\bOLAP\b", "олап"),
    (r"\bHTAP\b", "эйч тап"),
    (r"\bDDL\b", "дэ дэ эл"),
    (r"\bDML\b", "дэ эм эл"),
    (r"\bDCL\b", "дэ цэ эл"),
    (r"\bTCL\b", "ти цэ эл"),
    (r"\bWAL\b", "вал"),
    (r"\bCREATE\s+DATABASE\b", "создать базу данных"),
    (r"\bDROP\s+DATABASE\b", "удалить базу данных"),
    (r"\bALTER\s+DATABASE\b", "изменить базу данных"),
    (r"\bCREATE\s+TABLE\b", "создать таблицу"),
    (r"\bDROP\s+TABLE\b", "удалить таблицу"),
    (r"\bALTER\s+TABLE\b", "изменить таблицу"),
    (r"\bCREATE\s+DOMAIN\b", "создать домен"),
    (r"\bDROP\s+DOMAIN\b", "удалить домен"),
    (r"\bALTER\s+DOMAIN\b", "изменить домен"),
    (r"\bCREATE\s+VIEW\b", "создать представление"),
    (r"\bDROP\s+VIEW\b", "удалить представление"),
    (r"\bGROUP\s+BY\b", "группировка по"),
    (r"\bORDER\s+BY\b", "сортировка по"),
    (r"\bUNION\s+ALL\b", "объединение всех"),
    (r"\bCURRENT\s+DATE\b", "текущая дата"),
    (r"\bCURRENT\s+TIME\b", "текущее время"),
    (r"\bCHAR\s+LENGTH\b", "длина строки"),
    (r"\bIS\s+NULL\b", "является null"),
    (r"\bINNER\s+JOIN\b", "внутреннее соединение"),
    (r"\bLEFT\s+JOIN\b", "левое соединение"),
    (r"\bRIGHT\s+JOIN\b", "правое соединение"),
    (r"\bFULL\s+JOIN\b", "полное соединение"),
    (r"\bCROSS\s+JOIN\b", "перекрёстное соединение"),
    (r"\bSELF\s+JOIN\b", "самосоединение"),
    (r"\bPRIMARY\s+KEY\b", "первичный ключ"),
    (r"\bFOREIGN\s+KEY\b", "внешний ключ"),
    (r"\bNOT\s+NULL\b", "не null"),
    (r"\bAUTO\s*INCREMENT\b", "автоинкремент"),
    (r"\bINNER\b", "внутреннее"),
    (r"\bLEFT\b", "левое"),
    (r"\bRIGHT\b", "правое"),
    (r"\bFULL\b", "полное"),
    (r"\bCROSS\b", "перекрёстное"),
    (r"\bSELF\b", "самосоединение"),
    (r"\bBIGINT\b", "большое целое"),
    (r"\bSMALLINT\b", "малое целое"),
    (r"\bDOUBLE\b", "двойной точности"),
    (r"\bINTERVAL\b", "интервал"),
    (r"\bJSON\b", "джейсон"),
    (r"\bUUID\b", "универсальный идентификатор"),
    (r"\bTIMESTAMPTZ\b", "таймстамп с часовым поясом"),
    (r"\bARRAY\b", "массив"),
    (r"\bBYTEA\b", "байтовый массив"),
    (r"\bENUM\b", "перечисление"),
    (r"\bXML\b", "икс эм эл"),
    (r"\bID\b", "идентификатор"),
    (r"\bAUTO\b", "авто"),
    (r"\bINCREMENT\b", "инкремент"),
    (r"\bCREATE\b", "создать"),
    (r"\bALTER\b", "изменить"),
    (r"\bDROP\b", "удалить"),
    (r"\bDATABASE\b", "база данных"),
    (r"\bTABLE\b", "таблица"),
    (r"\bDOMAIN\b", "домен"),
    (r"\bVIEW\b", "представление"),
    (r"\bDISTINCT\b", "уникальные"),
    (r"\bHAVING\b", "условие групп"),
    (r"\bLIMIT\b", "ограничение"),
    (r"\bOFFSET\b", "смещение"),
    (r"\bEXISTS\b", "существует"),
    (r"\bUNION\b", "объединение"),
    (r"\bINTERSECT\b", "пересечение"),
    (r"\bEXCEPT\b", "разность"),
    (r"\bLIKE\b", "по образцу"),
    (r"\bBETWEEN\b", "между"),
    (r"\bASC\b", "по возрастанию"),
    (r"\bDESC\b", "по убыванию"),
    (r"\bGRANT\b", "предоставить права"),
    (r"\bREVOKE\b", "отозвать права"),
    (r"\bTRUNCATE\b", "очистить таблицу"),
    (r"\bSUM\b", "сумма"),
    (r"\bAVG\b", "среднее"),
    (r"\bMIN\b", "минимум"),
    (r"\bMAX\b", "максимум"),
    (r"\bCOUNT\b", "количество"),
    (r"\bLOWER\b", "нижний регистр"),
    (r"\bUPPER\b", "верхний регистр"),
    (r"\bMONTH\b", "месяц"),
    (r"\bYEAR\b", "год"),
    (r"\bIN\b", "в списке"),
    (r"\bIS\b", "это"),
    (r"\bNULL\b", "нул"),
    (r"\bINTEGER\b", "целое"),
    (r"\bINT\b", "целое"),
    (r"\bVARCHAR\b", "варчар"),
    (r"\bCHAR\b", "чар"),
    (r"\bTEXT\b", "текст"),
    (r"\bDATE\b", "дата"),
    (r"\bTIME\b", "время"),
    (r"\bTIMESTAMP\b", "таймстамп"),
    (r"\bBOOLEAN\b", "логический"),
    (r"\bDECIMAL\b", "десятичное"),
    (r"\bNUMERIC\b", "десятичное"),
    (r"\bFLOAT\b", "вещественное"),
    (r"\bREAL\b", "вещественное"),
    (r"\bBLOB\b", "бинарный объект"),
    (r"\bCLOB\b", "текстовый объект"),
    (r"\bUNIQUE\b", "уникальный"),
    (r"\bCHECK\b", "проверка"),
    (r"\bDEFAULT\b", "по умолчанию"),
    (r"\bREFERENCES\b", "ссылается на"),
    (r"\bSERIAL\b", "серийный"),
    (r"\bJSONB\b", "джейсон би"),
    (r"\bRETURNING\b", "возвращает"),
    (r"\bTOP\b", "верхние"),
    (r"\bSEQUENCE\b", "последовательность"),
    (r"\bROWNUM\b", "номер строки"),
    (r"\bIDENTITY\b", "идентификатор"),
    (r"\bPL/SQL\b", "пи эл эс кю эл"),
    (r"\bCOMMIT\b", "коммит"),
    (r"\bROLLBACK\b", "роллбэк"),
    (r"\bBEGIN\b", "бигин"),
    (r"\bSELECT\b", "селект"),
    (r"\bUPDATE\b", "апдейт"),
    (r"\bINSERT\b", "инсерт"),
    (r"\bDELETE\b", "делит"),
    (r"\bWHERE\b", "вэар"),
    (r"\bFROM\b", "фром"),
    (r"\bJOIN\b", "джойн"),
    (r"\bAtomicity\b", "атомисити"),
    (r"\bConsistency\b", "консистенси"),
    (r"\bIsolation\b", "изолейшн"),
    (r"\bDurability\b", "дьюрабилити"),
    (r"\bLow-code\b", "лоу код"),
]


@dataclass
class Section:
    title: str
    blocks: list[tuple] = field(default_factory=list)


@dataclass
class Track:
    id: str
    title: str
    text: str
    file: Path | None = None
    duration: float = 0.0


# ------------------------------------------------------------------ markdown


def parse_blocks(source: str) -> list[tuple]:
    lines = source.replace("\r\n", "\n").split("\n")
    blocks: list[tuple] = []
    i = 0
    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        if not s:
            i += 1
            continue

        if s.startswith("```"):
            i += 1
            buf: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i].rstrip())
                i += 1
            i += 1
            blocks.append(("code", "\n".join(buf)))
            continue

        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            blocks.append(("h", len(m.group(1)), m.group(2).strip()))
            i += 1
            continue

        if s.startswith("|"):
            head = [c.strip() for c in s.strip("|").split("|")]
            if i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1].strip()):
                i += 2
                rows: list[list[str]] = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    rows.append(
                        [c.strip() for c in lines[i].strip().strip("|").split("|")]
                    )
                    i += 1
                blocks.append(("table", head, rows))
                continue

        if re.match(r"^\s*[-*]\s+", s):
            items: list[str] = []
            while i < len(lines) and re.match(r"^\s*[-*]\s+", lines[i]):
                items.append(re.sub(r"^\s*[-*]\s+", "", lines[i]).strip())
                i += 1
            blocks.append(("list", False, items))
            continue

        if re.match(r"^\s*\d+\.\s+", s):
            items = []
            while i < len(lines) and re.match(r"^\s*\d+\.\s+", lines[i]):
                items.append(re.sub(r"^\s*\d+\.\s+", "", lines[i]).strip())
                i += 1
            blocks.append(("list", True, items))
            continue

        if s.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]).strip())
                i += 1
            blocks.append(("quote", " ".join(buf)))
            continue

        if re.match(r"^-{3,}$", s):
            blocks.append(("hr",))
            i += 1
            continue

        buf = [raw.strip()]
        i += 1
        while i < len(lines):
            t = lines[i].strip()
            if not t:
                break
            if (
                re.match(r"^(#{1,4}\s|[-*]\s|\d+\.\s|>|```)", t)
                or re.match(r"^-{3,}$", t)
                or t.startswith("|")
            ):
                break
            buf.append(t)
            i += 1
        blocks.append(("p", " ".join(buf)))

    return blocks


def split_sections(blocks: list[tuple]) -> tuple[str, list[Section]]:
    chapter_title = ""
    sections: list[Section] = []
    current: Section | None = None

    for block in blocks:
        if block[0] == "h":
            level, text = block[1], block[2]
            if level == 1:
                chapter_title = text
                continue
            if level == 2:
                if current:
                    sections.append(current)
                current = Section(title=text)
                continue
        if current is not None:
            current.blocks.append(block)

    if current:
        sections.append(current)
    return chapter_title, sections


# ------------------------------------------------------------------ text prep


def apply_terms(text: str) -> str:
    for pattern, replacement in TERMS:
        flags = re.IGNORECASE if re.search(r"[A-Za-z]", pattern) else 0
        text = re.sub(pattern, replacement, text, flags=flags)
    return text


def normalize_symbols(text: str) -> str:
    text = re.sub(r"(\d)\s*[–-]\s*(\d)", r"\1 до \2", text)
    text = text.replace("-", " ")
    text = text.replace("→", ", затем ")
    text = text.replace("←", ", затем ")
    text = text.replace("↓", ", затем ")
    text = text.replace("↑", ", затем ")
    text = text.replace("↔", ", затем ")
    text = text.replace("—", ", ")
    text = text.replace("–", ", ")
    text = text.replace("=", " равно ")
    text = text.replace("+", " плюс ")
    text = text.replace("×", " умножить на ")
    text = text.replace("%", " процентов")
    text = text.replace("№", "номер ")
    text = text.replace("&", " и ")
    text = text.replace("~", " около ")
    text = text.replace("≤", " меньше или равно ")
    text = text.replace("≥", " больше или равно ")
    text = text.replace("≠", " не равно ")
    text = text.replace("*", " все ")
    text = text.replace("|", " ")
    text = text.replace("_", " ")
    text = text.replace(";", ". ")
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def clean_inline(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\*([^*\n]+)\*", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!])", r"\1", text)
    text = text.replace("&nbsp;", " ").replace("&mdash;", "—").replace("&ndash;", "–")
    text = text.replace("_", " ")
    text = apply_terms(text)
    text = normalize_symbols(text)
    text = re.sub(r"\.\.+", ".", text)
    return text.strip(" ,.")


def code_to_speech(code: str) -> str:
    if re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER|DROP)\b", code, re.I):
        return ""

    lines = [line.rstrip() for line in code.splitlines() if line.strip()]
    if not lines:
        return ""

    if any(ch in code for ch in "↓→↔├└│"):
        cleaned: list[str] = []
        for line in lines:
            line = (
                line.replace("↓", " ")
                .replace("→", ", затем ")
                .replace("←", ", затем ")
                .replace("↔", " и ")
            )
            line = re.sub(r"[├└│─]+", " ", line)
            line = clean_inline(line)
            line = line.strip(" .,")
            if not line:
                continue
            if line.upper() in {"HTTPS", "SQL"}:
                line = "через " + line
            cleaned.append(line)
        if cleaned:
            return ". ".join(cleaned) + "."

    return ""


def table_to_speech(head: list[str], rows: list[list[str]]) -> str:
    head = [clean_inline(h) for h in head]
    out: list[str] = []

    if len(head) == 2:
        for row in rows:
            if len(row) < 2:
                continue
            left = clean_inline(row[0])
            right = clean_inline(row[1])
            if left and right:
                out.append(f"{left}. {right}.")
    else:
        for row in rows:
            if not row:
                continue
            label = clean_inline(row[0])
            parts: list[str] = []
            for j, cell in enumerate(row[1:], start=1):
                if j < len(head) and cell.strip():
                    parts.append(f"{head[j]}: {clean_inline(cell)}")
            if label and parts:
                out.append(f"{label}. " + ". ".join(parts) + ".")
            elif label:
                out.append(f"{label}.")

    return " ".join(out)


def list_to_speech(ordered: bool, items: list[str]) -> str:
    out: list[str] = []
    for idx, item in enumerate(items, start=1):
        text = clean_inline(item)
        if not text:
            continue
        if not text.endswith((".", "!", "?", "…")):
            text += "."
        if ordered:
            prefix = ORDINALS[idx - 1] if idx <= len(ORDINALS) else f"Пункт {idx}"
            out.append(f"{prefix}. {text}")
        else:
            out.append(text)
    return " ".join(out)


def section_text(section: Section) -> str:
    parts: list[str] = []
    title = clean_inline(section.title)
    if not title.endswith((".", "!", "?", "…")):
        title += "."
    parts.append(title)

    if section.title.lower().startswith("быстрое повторение"):
        parts.append("Повторим главное по каждому вопросу.")

    for block in section.blocks:
        kind = block[0]
        if kind in {"p", "quote"}:
            text = clean_inline(block[1])
            if text:
                if not text.endswith((".", "!", "?", "…", ":", ";", ",")):
                    text += "."
                parts.append(text)
        elif kind == "list":
            text = list_to_speech(block[1], block[2])
            if text:
                parts.append(text)
        elif kind == "table":
            text = table_to_speech(block[1], block[2])
            if text:
                parts.append(text)
        elif kind == "code":
            text = code_to_speech(block[1])
            if text:
                parts.append(text)
        elif kind == "h":
            text = clean_inline(block[2])
            if text:
                parts.append(text + ".")

    text = " ".join(parts)
    text = re.sub(r"\.\s*\.", ".", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def split_chunks(text: str, max_chars: int) -> list[str]:
    sentences = re.split(r"(?<=[.!?…])\s+", text)
    chunks: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        if current:
            chunks.append(current.strip())
            current = ""

    for sentence in sentences:
        if not sentence:
            continue
        if len(current) + len(sentence) + 1 <= max_chars:
            current += (" " if current else "") + sentence
            continue
        flush()
        if len(sentence) <= max_chars:
            current = sentence
            continue
        words = sentence.split()
        for word in words:
            if len(current) + len(word) + 1 <= max_chars:
                current += (" " if current else "") + word
            else:
                flush()
                current = word
    flush()
    return chunks


# --------------------------------------------------------------------- audio


FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def run_ffmpeg(args: list[str]) -> None:
    result = subprocess.run(
        [FFMPEG, "-y", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {result.stderr[-800:]}")


def make_silence(path: Path, seconds: float = 0.8) -> None:
    if path.exists() and path.stat().st_size > 1024:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=24000:cl=mono",
            "-t",
            str(seconds),
            "-c:a",
            "libmp3lame",
            "-b:a",
            "96k",
            str(path),
        ]
    )


def concat_mp3(files: list[Path], out: Path, silence: Path | None = None) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    list_file = out.with_suffix(".concat.txt")
    lines: list[str] = []
    for idx, file in enumerate(files):
        lines.append(f"file '{file.as_posix()}'")
        if silence is not None and idx < len(files) - 1:
            lines.append(f"file '{silence.as_posix()}'")
    list_file.write_text("\n".join(lines), encoding="utf-8")
    try:
        run_ffmpeg(
            [
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c",
                "copy",
                str(out),
            ]
        )
        if not out.exists() or out.stat().st_size < 1024:
            raise RuntimeError("ffmpeg produced an empty file")
    except Exception:
        run_ffmpeg(
            [
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c:a",
                "libmp3lame",
                "-b:a",
                "96k",
                str(out),
            ]
        )
    finally:
        list_file.unlink(missing_ok=True)


def mp3_duration(path: Path) -> float:
    try:
        return float(MP3(path).info.length)
    except Exception:
        return 0.0


async def synth_ws(
    text: str,
    voice: str,
    rate: str,
    out: Path,
    bitrate: int = 96,
) -> None:
    """Синтез через тот же Edge WebSocket, но с 96 кбит/с.

    Штатный edge-tts жёстко просит 48 кбит/с, а на нём русские голоса
    часто отдают пустой ответ. 96 кбит/с работает стабильнее.
    """
    config = edge_comm.TTSConfig(
        voice=voice,
        rate=rate,
        volume="+0%",
        pitch="+0Hz",
        boundary="WordBoundary",
    )
    url = (
        f"{WSS_URL}&ConnectionId={edge_comm.connect_id()}"
        f"&Sec-MS-GEC={DRM.generate_sec_ms_gec()}"
        f"&Sec-MS-GEC-Version={SEC_MS_GEC_VERSION}"
    )
    audio = bytearray()
    turn_ended = False
    timeout = aiohttp.ClientTimeout(total=300)

    async with aiohttp.ClientSession(trust_env=True, timeout=timeout) as session:
        async with session.ws_connect(
            url,
            compress=15,
            headers=DRM.headers_with_muid(WSS_HEADERS),
            ssl=edge_comm.SSL_CTX,
        ) as ws:
            await ws.send_str(
                f"X-Timestamp:{edge_comm.date_to_string()}\r\n"
                "Content-Type:application/json; charset=utf-8\r\n"
                "Path:speech.config\r\n\r\n"
                '{"context":{"synthesis":{"audio":{"metadataoptions":'
                '{"sentenceBoundaryEnabled":"false","wordBoundaryEnabled":"true"},'
                f'"outputFormat":"audio-24khz-{bitrate}kbitrate-mono-mp3"'
                "}}}}\r\n"
            )
            await ws.send_str(
                edge_comm.ssml_headers_plus_data(
                    edge_comm.connect_id(),
                    edge_comm.date_to_string(),
                    edge_comm.mkssml(config, xml_escape(text)),
                )
            )

            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    raw = msg.data.encode("utf-8")
                    params, _ = edge_comm.get_headers_and_data(
                        raw, raw.find(b"\r\n\r\n")
                    )
                    if params.get(b"Path") == b"turn.end":
                        turn_ended = True
                        break
                elif msg.type == aiohttp.WSMsgType.BINARY:
                    header_len = int.from_bytes(msg.data[:2], "big")
                    params, data = edge_comm.get_headers_and_data(
                        msg.data, header_len
                    )
                    if params.get(b"Path") == b"audio":
                        audio.extend(data)
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    raise RuntimeError("websocket error")

    if not audio:
        raise RuntimeError("no audio received")
    if not turn_ended:
        raise RuntimeError("incomplete audio")
    out.write_bytes(bytes(audio))


async def synth_with_retry(text: str, voice: str, rate: str, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for attempt in range(1, 13):
        try:
            await synth_ws(text, voice, rate, out)
            if out.exists() and out.stat().st_size > 1024:
                return
            last_error = RuntimeError("empty audio file")
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            print(f"    попытка {attempt} не удалась: {type(exc).__name__}", flush=True)
            if out.exists() and out.stat().st_size < 1024:
                out.unlink(missing_ok=True)
        await asyncio.sleep(2 + attempt)
    raise RuntimeError(f"не удалось синтезировать текст: {last_error}")


async def synth_chunk_resilient(
    text: str,
    voice: str,
    voice_short: str,
    rate: str,
    cache_file: Path,
    depth: int = 0,
) -> None:
    if cache_file.exists() and cache_file.stat().st_size > 1024:
        return
    try:
        await synth_with_retry(text, voice, rate, cache_file)
        return
    except Exception:
        if depth >= 3 or len(text) < 250:
            raise
        mid = len(text) // 2
        cuts = [m.end() for m in re.finditer(r"[.!?…]\s+", text)]
        split_at = min(cuts, key=lambda p: abs(p - mid)) if cuts else text.rfind(" ", 0, mid)
        if split_at <= 0 or split_at >= len(text):
            split_at = mid
        left = text[:split_at].strip()
        right = text[split_at:].strip()
        if not left or not right:
            raise
        print(
            f"    дроблю кусок {len(text)} -> {len(left)} + {len(right)}",
            flush=True,
        )
        left_key = hashlib.sha1(f"{voice}|{rate}|{left}".encode("utf-8")).hexdigest()
        right_key = hashlib.sha1(f"{voice}|{rate}|{right}".encode("utf-8")).hexdigest()
        left_file = CACHE / voice_short / f"{left_key}.mp3"
        right_file = CACHE / voice_short / f"{right_key}.mp3"
        await synth_chunk_resilient(left, voice, voice_short, rate, left_file, depth + 1)
        await asyncio.sleep(1)
        await synth_chunk_resilient(right, voice, voice_short, rate, right_file, depth + 1)
        concat_mp3([left_file, right_file], cache_file)


async def synth_track(
    text: str,
    voice: str,
    voice_short: str,
    rate: str,
    out: Path,
    max_chars: int,
    force: bool,
) -> None:
    chunks = split_chunks(text, max_chars)
    if not chunks:
        raise ValueError("пустой текст дорожки")

    chunk_files: list[Path] = []
    for idx, chunk in enumerate(chunks, start=1):
        key = hashlib.sha1(f"{voice}|{rate}|{chunk}".encode("utf-8")).hexdigest()
        cache_file = CACHE / voice_short / f"{key}.mp3"
        if force and cache_file.exists():
            cache_file.unlink()
        if not cache_file.exists() or cache_file.stat().st_size < 1024:
            print(f"    кусок {idx}/{len(chunks)} ({len(chunk)} символов)", flush=True)
            await synth_chunk_resilient(chunk, voice, voice_short, rate, cache_file)
        chunk_files.append(cache_file)

    if len(chunk_files) == 1:
        shutil.copyfile(chunk_files[0], out)
    else:
        concat_mp3(chunk_files, out)


# -------------------------------------------------------------------- player


PLAYER_CSS = """
.audio-hero .lead{margin-bottom:1.2rem}
.player-card{
  position:sticky; top:0; z-index:20; background:var(--card);
  border:1px solid var(--line); border-radius:14px; padding:14px 18px;
  box-shadow:0 8px 24px rgba(15,23,42,.10); margin:1.2rem 0;
}
.player-now{font-weight:650; font-size:.98rem; margin-bottom:8px; min-height:1.4em}
.player-row{display:flex; align-items:center; gap:10px; flex-wrap:wrap}
.player-btn{
  border:1px solid var(--line); background:var(--card); color:var(--ink);
  border-radius:9px; padding:8px 12px; font:inherit; font-weight:650; cursor:pointer;
}
.player-btn:hover{border-color:var(--accent)}
.player-btn.play{background:var(--accent); border-color:var(--accent); color:var(--btn-ink); min-width:44px}
#seek{flex:1; min-width:140px; accent-color:var(--accent)}
.player-time{font-size:.82rem; color:var(--muted); font-variant-numeric:tabular-nums; white-space:nowrap}
.player-speed{border:1px solid var(--line); border-radius:8px; padding:7px 8px; background:var(--card); color:var(--ink); font:inherit; font-size:.82rem}
.tracklist{list-style:none; padding:0; margin:1rem 0}
.tracklist li{margin:0 0 8px}
.tracklist button{
  width:100%; display:flex; align-items:center; gap:12px; text-align:left;
  border:1px solid var(--line); border-radius:11px; background:var(--card);
  padding:11px 14px; color:var(--ink); font:inherit; cursor:pointer;
}
.tracklist button:hover{border-color:var(--accent)}
.tracklist li.active button{border-color:var(--accent); background:var(--accent-soft)}
.tracklist .num{font-size:.78rem; color:var(--muted); min-width:1.6em}
.tracklist .name{flex:1; font-weight:600}
.tracklist .dur{font-size:.8rem; color:var(--muted); font-variant-numeric:tabular-nums}
.audio-note{font-size:.88rem; color:var(--muted); margin-top:1.4rem}
@media (max-width:700px){
  .player-card{padding:12px}
  .player-time{width:100%; order:5}
}
"""

PLAYER_JS = """
(function(){
  var tracks = __TRACKS__;
  var audio = document.getElementById('audio');
  var playBtn = document.getElementById('play');
  var prevBtn = document.getElementById('prev');
  var nextBtn = document.getElementById('next');
  var seek = document.getElementById('seek');
  var timeEl = document.getElementById('time');
  var titleEl = document.getElementById('now-title');
  var speedEl = document.getElementById('speed');
  var sleepBtn = document.getElementById('sleep');
  var items = Array.prototype.slice.call(document.querySelectorAll('.tracklist button'));
  var current = 0;
  var sleepTimer = null;
  var sleepMinutes = 0;

  function fmt(sec){
    if (!isFinite(sec) || sec < 0) sec = 0;
    sec = Math.floor(sec);
    var m = Math.floor(sec / 60), s = sec % 60;
    return m + ':' + (s < 10 ? '0' : '') + s;
  }
  function key(i){ return 'exam-audio-' + tracks[i].id; }
  function savePos(){
    try { localStorage.setItem(key(current), String(audio.currentTime || 0)); } catch(e){}
  }
  function restorePos(){
    try {
      var v = parseFloat(localStorage.getItem(key(current)) || '0');
      if (isFinite(v) && v > 2 && v < (audio.duration || 0) - 3) audio.currentTime = v;
    } catch(e){}
  }
  function setActive(){
    items.forEach(function(btn, idx){
      btn.parentElement.classList.toggle('active', idx === current);
    });
    titleEl.textContent = tracks[current].title;
  }
  function load(i, autoplay){
    current = (i + tracks.length) % tracks.length;
    audio.src = tracks[current].file;
    audio.load();
    setActive();
    if (autoplay) {
      var p = audio.play();
      if (p && p.catch) p.catch(function(){});
    }
  }
  function toggle(){
    if (!audio.src) { load(current, true); return; }
    if (audio.paused) {
      var p = audio.play();
      if (p && p.catch) p.catch(function(){});
    } else {
      audio.pause();
    }
  }
  function updatePlay(){
    playBtn.textContent = audio.paused ? '▶' : '❚❚';
    playBtn.setAttribute('aria-label', audio.paused ? 'Играть' : 'Пауза');
  }
  function updateTime(){
    var d = audio.duration || tracks[current].duration || 0;
    timeEl.textContent = fmt(audio.currentTime) + ' / ' + fmt(d);
    if (d > 0) seek.value = String(Math.round(audio.currentTime / d * 1000));
  }

  audio.addEventListener('loadedmetadata', function(){ restorePos(); updateTime(); });
  audio.addEventListener('timeupdate', function(){ updateTime(); if (Math.floor(audio.currentTime) % 5 === 0) savePos(); });
  audio.addEventListener('play', updatePlay);
  audio.addEventListener('pause', function(){ updatePlay(); savePos(); });
  audio.addEventListener('ended', function(){
    savePos();
    if (current < tracks.length - 1) load(current + 1, true);
    else { audio.currentTime = 0; updatePlay(); }
  });

  playBtn.addEventListener('click', toggle);
  prevBtn.addEventListener('click', function(){
    if (audio.currentTime > 5) { audio.currentTime = 0; return; }
    load(current - 1, !audio.paused);
  });
  nextBtn.addEventListener('click', function(){ load(current + 1, !audio.paused); });
  seek.addEventListener('input', function(){
    var d = audio.duration || 0;
    if (d > 0) audio.currentTime = Number(seek.value) / 1000 * d;
  });
  speedEl.addEventListener('change', function(){
    audio.playbackRate = parseFloat(speedEl.value);
    try { localStorage.setItem('exam-audio-speed', speedEl.value); } catch(e){}
  });
  items.forEach(function(btn, idx){
    btn.addEventListener('click', function(){ load(idx, true); });
  });

  sleepBtn.addEventListener('click', function(){
    var values = [0, 15, 30, 60];
    var labels = ['Таймер сна', 'Сон 15 мин', 'Сон 30 мин', 'Сон 60 мин'];
    var idx = values.indexOf(sleepMinutes);
    idx = (idx + 1) % values.length;
    sleepMinutes = values[idx];
    sleepBtn.textContent = labels[idx];
    if (sleepTimer) { clearTimeout(sleepTimer); sleepTimer = null; }
    if (sleepMinutes > 0) {
      sleepTimer = setTimeout(function(){
        audio.pause();
        sleepMinutes = 0;
        sleepBtn.textContent = 'Таймер сна';
      }, sleepMinutes * 60000);
    }
  });

  try {
    var savedSpeed = localStorage.getItem('exam-audio-speed');
    if (savedSpeed) { speedEl.value = savedSpeed; audio.playbackRate = parseFloat(savedSpeed); }
  } catch(e){}

  if ('mediaSession' in navigator) {
    navigator.mediaSession.setActionHandler('play', toggle);
    navigator.mediaSession.setActionHandler('pause', function(){ audio.pause(); });
    navigator.mediaSession.setActionHandler('previoustrack', function(){ load(current - 1, true); });
    navigator.mediaSession.setActionHandler('nexttrack', function(){ load(current + 1, true); });
  }
  var _setActive = setActive;
  setActive = function(){
    _setActive();
    if ('mediaSession' in navigator && window.MediaMetadata) {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: tracks[current].title,
        artist: 'Подготовка к экзамену по БД',
        album: document.title.replace(/ —.*$/, '')
      });
    }
  };
  setActive();
  updatePlay();
  updateTime();
})();
"""


def build_audio_page(
    stem: str,
    chapter_title: str,
    voice_label: str,
    tracks: list[Track],
    chapter_file: Path,
    total_duration: float,
) -> Path:
    sys.path.insert(0, str(BASE))
    import build  # noqa: PLC0415

    track_data = [
        {
            "id": t.id,
            "title": t.title,
            "file": t.file.relative_to(BASE).as_posix() if t.file else "",
            "duration": round(t.duration, 1),
        }
        for t in tracks
    ]
    tracks_json = json.dumps(track_data, ensure_ascii=False).replace("</", "<\\/")

    items_html = "".join(
        f'<li><button type="button" data-index="{idx}">'
        f'<span class="num">{idx + 1:02d}</span>'
        f'<span class="name">{t.title}</span>'
        f'<span class="dur">{int(t.duration // 60)}:{int(t.duration % 60):02d}</span>'
        f"</button></li>"
        for idx, t in enumerate(tracks)
    )

    question_count = sum(1 for t in tracks if t.title.lower().startswith("вопрос"))
    body = f"""
<style>{PLAYER_CSS}</style>
<section class="audio-hero">
  <div class="eyebrow">Аудиоверсия</div>
  <h1>{chapter_title}</h1>
  <p class="lead">Вопросов: {question_count} · {int(total_duration // 60)} мин · голос {voice_label} · edge-tts</p>
  <div class="actions">
    <button class="btn primary" id="play-all" type="button">Слушать главу</button>
    <a class="btn" href="{chapter_file.relative_to(BASE).as_posix()}" download>Скачать главу MP3</a>
  </div>
</section>

<div class="player-card">
  <div class="player-now" id="now-title">Выберите дорожку</div>
  <audio id="audio" preload="metadata"></audio>
  <div class="player-row">
    <button class="player-btn" id="prev" type="button" aria-label="Предыдущая">◀</button>
    <button class="player-btn play" id="play" type="button" aria-label="Играть">▶</button>
    <button class="player-btn" id="next" type="button" aria-label="Следующая">▶|</button>
    <input id="seek" type="range" min="0" max="1000" value="0" step="1" aria-label="Перемотка">
    <span class="player-time" id="time">0:00 / 0:00</span>
    <select class="player-speed" id="speed" aria-label="Скорость">
      <option value="0.75">0.75×</option>
      <option value="0.9">0.9×</option>
      <option value="1" selected>1×</option>
      <option value="1.15">1.15×</option>
      <option value="1.3">1.3×</option>
      <option value="1.5">1.5×</option>
    </select>
    <button class="player-btn" id="sleep" type="button">Таймер сна</button>
  </div>
</div>

<ol class="tracklist">
  {items_html}
</ol>

<p class="audio-note">
  Текст читается без таблиц-картинок и SQL-кода, но схемы и сравнения проговариваются словами.
  Позиция и скорость запоминаются в браузере.
</p>

<script>window.__AUDIO_TRACKS__ = {tracks_json};</script>
<script>{PLAYER_JS.replace("__TRACKS__", "window.__AUDIO_TRACKS__")}</script>
<script>
(function(){{
  var b = document.getElementById('play-all');
  if (b) b.addEventListener('click', function(){{
    var first = document.querySelector('.tracklist button');
    if (first) first.click();
  }});
}})();
</script>
"""
    out = BASE / "audio.html"
    out.write_text(
        build.page_shell(
            f"Аудио: {chapter_title}",
            "Аудиоверсия",
            body,
            "index.html",
        ),
        encoding="utf-8",
    )
    return out


# ---------------------------------------------------------------------- main


def chapter_number(stem: str) -> int | None:
    match = re.match(r"(\d+)", stem)
    return int(match.group(1)) if match else None


async def build_samples(sample_text: str, rate: str, force: bool) -> None:
    sample_dir = AUDIO / "samples"
    sample_dir.mkdir(parents=True, exist_ok=True)
    print("Сэмплы голосов:")
    for name in SAMPLE_VOICES:
        voice = VOICES[name]
        out = sample_dir / f"{name}.mp3"
        if force and out.exists():
            out.unlink()
        if not out.exists() or out.stat().st_size < 1024:
            print(f"  {name} ({voice})")
            await synth_with_retry(sample_text, voice, rate, out)
        print(f"  + {out.relative_to(BASE)} · {mp3_duration(out):.1f} с")


async def run(args: argparse.Namespace) -> None:
    source_path = MAT / args.file
    if not source_path.exists():
        source_path = MAT / f"{args.file}.md"
    if not source_path.exists():
        raise SystemExit(f"не найден файл: {args.file}")

    voice = VOICES.get(args.voice, args.voice)
    voice_short = args.voice if args.voice in VOICES else re.sub(r"\W+", "_", voice)
    chapter_stem = source_path.stem
    chapter_dir = AUDIO / voice_short / chapter_stem
    chapter_dir.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)

    if args.player_only:
        manifest_path = chapter_dir / "manifest.json"
        if not manifest_path.exists():
            raise SystemExit(f"нет манифеста: {manifest_path}")
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        tracks = [
            Track(
                id=t["id"],
                title=t["title"],
                text="",
                file=BASE / t["file"],
                duration=float(t["duration"]),
            )
            for t in data["tracks"]
        ]
        page = build_audio_page(
            chapter_stem,
            data["title"],
            VOICE_LABELS.get(data["voice_short"], data["voice"]),
            tracks,
            BASE / data["chapter_file"],
            float(data["duration"]),
        )
        print(f"Плеер: {page.relative_to(BASE)}")
        return

    source = source_path.read_text(encoding="utf-8")
    blocks = parse_blocks(source)
    chapter_title, sections = split_sections(blocks)
    if not sections:
        raise SystemExit("в файле нет разделов ##")

    question_sections = [s for s in sections if s.title.lower().startswith("вопрос")]
    chapter_no = chapter_number(chapter_stem)
    chapter_word = CHAPTER_WORDS.get(chapter_no or 0, str(chapter_no or ""))

    intro_text = (
        f"Глава {chapter_word}. {clean_inline(chapter_title)}. "
        f"В этой главе {questions_phrase(len(question_sections))}. "
        f"Слушайте по одному вопросу или всю главу подряд."
    )

    tracks: list[Track] = [
        Track(id="00_intro", title="Введение", text=intro_text),
    ]

    for idx, section in enumerate(sections, start=1):
        text = section_text(section)
        match = re.match(r"Вопрос\s+(\d+)", section.title, re.I)
        if match:
            num = int(match.group(1))
            track_id = f"{num:02d}_vopros_{num}"
            title = section.title
        elif section.title.lower().startswith("быстрое повторение"):
            track_id = f"{idx:02d}_summary"
            title = "Быстрое повторение"
            text += f" Это была {chapter_word} глава. Конец."
        else:
            track_id = f"{idx:02d}_section"
            title = section.title
        tracks.append(Track(id=track_id, title=title, text=text))

    print(f"Глава: {chapter_title}")
    print(f"Голос: {voice} ({voice_short})")
    print(f"Дорожек: {len(tracks)}")

    script_path = chapter_dir / "script.txt"
    script_path.write_text(
        "\n\n".join(f"### {t.title}\n{t.text}" for t in tracks), encoding="utf-8"
    )

    if args.dry_run:
        print(f"Черновик текста: {script_path.relative_to(BASE)}")
        for idx, track in enumerate(tracks, start=1):
            print(f"\n[{idx}] {track.title} · {len(track.text)} символов")
            print(track.text[:700] + ("…" if len(track.text) > 700 else ""))
        return

    for idx, track in enumerate(tracks, start=1):
        out = chapter_dir / f"{track.id}.mp3"
        print(f"[{idx}/{len(tracks)}] {track.title} -> {out.name} ({len(track.text)} символов)")
        if args.force and out.exists():
            out.unlink()
        if not out.exists() or out.stat().st_size < 1024:
            await synth_track(
                track.text,
                voice,
                voice_short,
                args.rate,
                out,
                args.max_chars,
                args.force,
            )
        track.file = out
        track.duration = mp3_duration(out)
        print(f"    готово: {track.duration:.1f} с")

    silence = TMP / "silence_08_96.mp3"
    make_silence(silence)
    chapter_file = chapter_dir / f"{chapter_stem}.mp3"
    concat_mp3([t.file for t in tracks if t.file], chapter_file, silence)
    total_duration = mp3_duration(chapter_file)
    print(f"Глава целиком: {chapter_file.relative_to(BASE)} · {total_duration / 60:.1f} мин")

    manifest = {
        "chapter": chapter_stem,
        "title": chapter_title,
        "voice": voice,
        "voice_short": voice_short,
        "rate": args.rate,
        "duration": round(total_duration, 1),
        "chapter_file": chapter_file.relative_to(BASE).as_posix(),
        "tracks": [
            {
                "id": t.id,
                "title": t.title,
                "file": t.file.relative_to(BASE).as_posix() if t.file else "",
                "duration": round(t.duration, 1),
            }
            for t in tracks
        ],
    }
    (chapter_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    globals_manifest = AUDIO / "manifest.json"
    if globals_manifest.exists():
        try:
            all_manifest = json.loads(globals_manifest.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            all_manifest = {"chapters": []}
    else:
        all_manifest = {"chapters": []}
    chapters = [c for c in all_manifest.get("chapters", []) if c.get("chapter") != chapter_stem]
    chapters.append(manifest)
    all_manifest["chapters"] = chapters
    globals_manifest.write_text(
        json.dumps(all_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if args.samples:
        sample_text = (
            f"Глава {chapter_word}. {clean_inline(chapter_title)}. "
            + clean_inline(sections[0].blocks[0][1])
            if sections and sections[0].blocks and sections[0].blocks[0][0] == "p"
            else intro_text
        )
        sample_text = sample_text[:900]
        await build_samples(sample_text, args.rate, args.force)

    if args.player:
        page = build_audio_page(
            chapter_stem,
            chapter_title,
            VOICE_LABELS.get(voice_short, voice),
            tracks,
            chapter_file,
            total_duration,
        )
        print(f"Плеер: {page.relative_to(BASE)}")

    print("Готово.")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Озвучка материалов через edge-tts")
    parser.add_argument("--file", default="01_osnovy_bd.md", help="файл в materials/")
    parser.add_argument("--voice", default=DEFAULT_VOICE, help="имя голоса или полный ID")
    parser.add_argument("--rate", default="+0%", help="скорость edge-tts, например +10%%")
    parser.add_argument("--max-chars", type=int, default=2500, help="размер куска текста")
    parser.add_argument("--samples", action="store_true", help="сделать сэмплы голосов")
    parser.add_argument("--player", action="store_true", help="собрать audio.html")
    parser.add_argument("--force", action="store_true", help="пересоздать всё заново")
    parser.add_argument("--dry-run", action="store_true", help="только показать текст без озвучки")
    parser.add_argument("--player-only", action="store_true", help="пересобрать audio.html по манифесту")
    args = parser.parse_args()

    asyncio.run(run(args))


if __name__ == "__main__":
    main()
