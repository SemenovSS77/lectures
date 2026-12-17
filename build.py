# -*- coding: utf-8 -*-
"""Сборка HTML-шпаргалок из Markdown.

Запуск:  python build.py
Результат: materials/*.html, index.html, all.html
"""

from __future__ import annotations

import html
import json
import re
import sys
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent
MAT = BASE / "materials"

# (файл, заголовок, подпись)
PAGES = [
    ("00_shablon_otveta.md", "Шаблон ответа", "Каркас ответа и тактика"),
    ("01_osnovy_bd.md", "Основы БД", "Вопросы 1–6"),
    ("02_modeli_dannyh.md", "Модели данных", "Вопросы 7–13"),
    ("03_relyacionnaya_teoriya.md", "Реляционная теория", "Вопросы 14–18"),
    ("04_sql.md", "SQL", "Вопросы 19, 20, 25"),
    ("05_proektirovanie.md", "Проектирование БД", "Вопросы 21–22"),
    ("06_bazy_znaniy.md", "Базы знаний и ИИ", "Вопросы 26–29"),
    ("razbor_zadachi_1_er.md", "Задача 1: ER-модель", "Разбор на примере фитнес-клуба"),
    ("razbor_zadachi_2_3nf.md", "Задача 2: 3НФ", "Разбор на примере накладной"),
    ("chek_list_14_dney.md", "Чек-лист на 14 дней", "План на 14 дней"),
]

PLAN = [
    ("Д1", "Вопросы 1–4 + шаблон ответа"),
    ("Д2", "Вопросы 5–8"),
    ("Д3", "Вопросы 9–12: модели данных"),
    ("Д4", "Вопросы 13 и 25: объектная модель и типы данных"),
    ("Д5", "Вопрос 14 + разбор задачи 2 (3НФ)"),
    ("Д6", "Вопросы 15–18: ключи, индексы, связи, целостность"),
    ("Д7", "Буфер: догнать или отдохнуть"),
    ("Д8", "Вопросы 19–20 + SQL-практика"),
    ("Д9", "Вопросы 21–22 + задача 1 (ER-модель)"),
    ("Д10", "ER ещё на двух предметных областях"),
    ("Д11", "Вопросы 26–29: базы знаний"),
    ("Д12", "Прогон задач 1 и 2 на время"),
    ("Д13", "Мок: два билета «вопрос + задача»"),
    ("Д14", "Только повторение по материалам"),
]


# ---------------------------------------------------------------- markdown

def inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    return text


_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "",
    "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def plain_inline(text: str) -> str:
    """Убрать инлайн-разметку Markdown, оставив читаемый текст."""
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.replace("`", "")
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", text)
    text = re.sub(r"</?[A-Za-z][^>]*>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def heading_anchor(heading_text: str, used: set[str]) -> str:
    """Якорь для заголовка H2: vopros-N, summary или транслит-слаг."""
    question = re.match(r"Вопрос\s+(\d+)", heading_text)
    if question:
        base = f"vopros-{question.group(1)}"
    elif heading_text.lower().startswith("быстрое повторение"):
        base = "summary"
    else:
        plain = plain_inline(heading_text).lower()
        latin = "".join(_TRANSLIT.get(ch, ch) for ch in plain)
        base = re.sub(r"[^a-z0-9]+", "-", latin).strip("-")[:48].strip("-") or "section"
    anchor = base
    suffix = 2
    while anchor in used:
        anchor = f"{base}-{suffix}"
        suffix += 1
    used.add(anchor)
    return anchor


def _is_table_start(lines: list[str], idx: int) -> bool:
    if idx + 1 >= len(lines):
        return False
    head = lines[idx].strip()
    sep = lines[idx + 1].strip()
    return head.startswith("|") and bool(re.match(r"^\|[\s:|-]+\|$", sep))


def md_to_html(
    source: str,
    heading_ids: bool = False,
    _used: set[str] | None = None,
) -> str:
    lines = source.replace("\r\n", "\n").split("\n")
    if heading_ids and _used is None:
        _used = set()
    out: list[str] = []
    i = 0

    while i < len(lines):
        raw = lines[i]
        s = raw.strip()

        if not s:
            i += 1
            continue

        # callout:  !!! min ... !!!
        m = re.match(r"^!!!\s*(\w+)\s*$", s)
        if m:
            kind = m.group(1)
            i += 1
            buf: list[str] = []
            while i < len(lines) and lines[i].strip() != "!!!":
                buf.append(lines[i])
                i += 1
            i += 1
            title = {
                "min": "Минимум на тройку",
                "plus": "На 4–5",
                "source": "Источник",
                "add": "Дополнение — в лекциях нет",
            }.get(kind, kind)
            inner = md_to_html("\n".join(buf), heading_ids=heading_ids, _used=_used)
            out.append(
                f'<div class="callout {kind}">'
                f'<div class="callout-title">{title}</div>{inner}</div>'
            )
            continue

        # code fence
        if s.startswith("```"):
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            code = html.escape("\n".join(buf))
            out.append(f"<pre><code>{code}</code></pre>")
            continue

        # heading
        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            level = len(m.group(1))
            heading_text = m.group(2)
            attrs = ""
            if heading_ids and level == 2 and _used is not None:
                attrs = f' id="{heading_anchor(heading_text, _used)}"'
            out.append(f"<h{level}{attrs}>{inline(heading_text)}</h{level}>")
            i += 1
            continue

        # horizontal rule
        if re.match(r"^-{3,}$", s):
            out.append("<hr>")
            i += 1
            continue

        # table
        if _is_table_start(lines, i):
            header = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            thead = "".join(f"<th>{inline(c)}</th>" for c in header)
            tbody = "".join(
                "<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>"
                for r in rows
            )
            out.append(
                '<div class="table-wrap"><table><thead><tr>'
                f"{thead}</tr></thead><tbody>{tbody}</tbody></table></div>"
            )
            continue

        # unordered list
        if re.match(r"^[-*]\s+", s):
            items: list[str] = []
            while i < len(lines) and re.match(r"^\s*[-*]\s+", lines[i]):
                items.append(re.sub(r"^\s*[-*]\s+", "", lines[i]))
                i += 1
            out.append(
                "<ul>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ul>"
            )
            continue

        # ordered list
        if re.match(r"^\d+\.\s+", s):
            items = []
            while i < len(lines) and re.match(r"^\s*\d+\.\s+", lines[i]):
                items.append(re.sub(r"^\s*\d+\.\s+", "", lines[i]))
                i += 1
            out.append(
                "<ol>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ol>"
            )
            continue

        # blockquote
        if s.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            inner = md_to_html("\n".join(buf), heading_ids=heading_ids, _used=_used)
            out.append(f"<blockquote>{inner}</blockquote>")
            continue

        # raw html
        if s.startswith("<"):
            out.append(raw)
            i += 1
            continue

        # paragraph
        buf = [raw]
        i += 1
        while i < len(lines):
            t = lines[i].strip()
            if not t:
                break
            if (
                re.match(r"^(#{1,4}\s|[-*]\s|\d+\.\s|>|```|!!!)", t)
                or re.match(r"^-{3,}$", t)
                or t.startswith("|")
                or t.startswith("<")
            ):
                break
            buf.append(lines[i])
            i += 1
        out.append("<p>" + inline(" ".join(x.strip() for x in buf)) + "</p>")

    return "\n".join(out)


def markdown_to_plain(source: str) -> str:
    """Плоский текст раздела для поиска по содержимому."""
    out: list[str] = []
    in_fence = False
    for raw in source.replace("\r\n", "\n").split("\n"):
        s = raw.strip()
        if s.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            if s:
                out.append(s)
            continue
        if (
            not s
            or s == "!!!"
            or re.match(r"^!!!\s*\w+\s*$", s)
            or re.match(r"^-{3,}$", s)
            or re.match(r"^\|[\s:|-]+\|$", s)
        ):
            continue
        s = re.sub(r"^#{1,6}\s+", "", s)
        s = re.sub(r"^>\s?", "", s)
        s = re.sub(r"^(?:[-*]|\d+\.)\s+", "", s)
        if s.startswith("|"):
            s = " ".join(c.strip() for c in s.strip("|").split("|") if c.strip())
        out.append(s)
    return plain_inline(" ".join(out))


def extract_sections(source: str) -> list[dict]:
    """Разделы H2 файла с теми же якорями, что ставит md_to_html."""
    used: set[str] = set()
    raw_sections: list[dict] = []
    current: dict | None = None
    in_fence = False
    for raw in source.replace("\r\n", "\n").split("\n"):
        s = raw.strip()
        if s.startswith("```"):
            in_fence = not in_fence
        elif not in_fence:
            m = re.match(r"^##\s+(.*)$", s)
            if m:
                heading_text = m.group(1)
                number = re.match(r"Вопрос\s+(\d+)", heading_text)
                current = {
                    "title": plain_inline(heading_text),
                    "anchor": heading_anchor(heading_text, used),
                    "num": int(number.group(1)) if number else None,
                    "lines": [],
                }
                raw_sections.append(current)
                continue
        if current is not None:
            current["lines"].append(raw)
    return [
        {
            "title": sec["title"],
            "anchor": sec["anchor"],
            "num": sec["num"],
            "text": markdown_to_plain("\n".join(sec["lines"])),
        }
        for sec in raw_sections
    ]


# ------------------------------------------------------------------- css

CSS = r"""
:root{
  --ink:#1f2937; --muted:#6b7280; --accent:#1d4ed8; --accent-soft:#eff6ff;
  --line:#e5e7eb; --paper:#eef2f7; --card:#ffffff;
  --min:#047857; --min-bg:#ecfdf5; --plus:#1d4ed8; --plus-bg:#eff6ff;
  --lead:#475569; --bar-bg:#e2e8f0; --badge-bg:#f1f5f9; --badge-ink:#64748b;
  --source-bg:#f8fafc; --source-border:#94a3b8; --source-ink:#64748b;
  --add-bg:#fff7ed; --add-border:#c2410c; --add-ink:#c2410c;
  --code-bg:#f1f5f9; --pre-bg:#f8fafc; --th-bg:#f8fafc;
  --note-bg:#fffbeb; --note-border:#fde68a;
  --btn-ink:#ffffff; --accent-strong:#1e40af;
  --mark-bg:#fde68a; --mark-ink:#1f2937;
}

html[data-theme="dark"]{
  --ink:#e5e7eb; --muted:#94a3b8; --accent:#60a5fa; --accent-soft:#172554;
  --line:#334155; --paper:#0b1120; --card:#111827;
  --min:#34d399; --min-bg:#0f2e24; --plus:#60a5fa; --plus-bg:#10233f;
  --lead:#cbd5e1; --bar-bg:#1e293b; --badge-bg:#1e293b; --badge-ink:#94a3b8;
  --source-bg:#0f172a; --source-border:#475569; --source-ink:#94a3b8;
  --add-bg:#2a1a0f; --add-border:#f97316; --add-ink:#fdba74;
  --code-bg:#0f172a; --pre-bg:#0b1220; --th-bg:#0f172a;
  --note-bg:#2a2410; --note-border:#a16207;
  --btn-ink:#0b1120; --accent-strong:#3b82f6;
  --mark-bg:#854d0e; --mark-ink:#fff7ed;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth; scroll-padding-top:130px}
body{
  margin:0; background:var(--paper); color:var(--ink);
  font-family:-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
  font-size:16px; line-height:1.65;
}
a{color:var(--accent); text-decoration:none}
a:hover{text-decoration:underline}
.topbar{
  max-width:900px; margin:0 auto; padding:14px 24px 0;
  display:flex; justify-content:space-between; gap:16px; align-items:center;
  font-size:14px; color:var(--muted);
}
.topbar a{font-weight:600}
.page{
  max-width:900px; margin:18px auto 40px; background:var(--card);
  padding:44px 52px 56px; border-radius:14px;
  box-shadow:0 1px 2px rgba(15,23,42,.06),0 12px 32px rgba(15,23,42,.06);
}
h1{font-size:2rem; line-height:1.2; margin:0 0 10px; letter-spacing:-.02em}
h2{
  font-size:1.32rem; line-height:1.3; margin:2.4rem 0 .8rem;
  padding-top:1.2rem; border-top:2px solid var(--line); letter-spacing:-.01em;
}
h3{font-size:1.1rem; margin:1.6rem 0 .5rem}
p{margin:.65rem 0}
ul,ol{margin:.6rem 0; padding-left:1.5rem}
li{margin:.28rem 0}
strong{font-weight:650}
code{
  background:var(--code-bg); border:1px solid var(--line); border-radius:5px;
  padding:.08em .35em; font-size:.9em;
  font-family:"Cascadia Code",Consolas,"Courier New",monospace;
}
pre{
  background:var(--pre-bg); border:1px solid var(--line); border-radius:10px;
  padding:16px 18px; overflow:auto; line-height:1.5; margin:1rem 0;
}
pre code{background:none; border:0; padding:0; font-size:.88em; white-space:pre}
blockquote{
  margin:1rem 0; padding:.4rem 0 .4rem 1rem; border-left:3px solid var(--line);
  color:var(--muted);
}
hr{border:0; border-top:1px solid var(--line); margin:2rem 0}
.table-wrap{overflow-x:auto; margin:1rem 0}
table{border-collapse:collapse; width:100%; font-size:.95rem}
th,td{border:1px solid var(--line); padding:8px 12px; text-align:left; vertical-align:top}
th{background:var(--th-bg); font-weight:650}
.callout{
  border-left:4px solid; border-radius:10px; padding:14px 18px; margin:1.1rem 0;
  break-inside:avoid;
}
.callout p{margin:.3rem 0}
.callout-title{
  font-size:.74rem; font-weight:750; letter-spacing:.08em; text-transform:uppercase;
  margin-bottom:6px;
}
.callout.min{background:var(--min-bg); border-color:var(--min)}
.callout.min .callout-title{color:var(--min)}
.callout.plus{background:var(--plus-bg); border-color:var(--plus)}
.callout.plus .callout-title{color:var(--plus)}
.callout.source{background:var(--source-bg); border-color:var(--source-border)}
.callout.source .callout-title{color:var(--source-ink)}
.callout.add{background:var(--add-bg); border-color:var(--add-border)}
.callout.add .callout-title{color:var(--add-ink)}
.footer{
  max-width:900px; margin:0 auto 32px; padding:0 24px;
  font-size:13px; color:var(--muted); text-align:center;
}
.theme-toggle{
  position:fixed; right:20px; bottom:20px; z-index:50;
  display:flex; align-items:center; gap:8px;
  padding:9px 14px; border-radius:999px;
  border:1px solid var(--line); background:var(--card); color:var(--ink);
  font:inherit; font-size:.82rem; font-weight:650; cursor:pointer;
  box-shadow:0 6px 20px rgba(15,23,42,.12);
}
.theme-toggle:hover{border-color:var(--accent)}
.theme-toggle .theme-icon{font-size:1rem; line-height:1}
.theme-toggle:focus-visible{outline:2px solid var(--accent); outline-offset:2px}

/* index */
.hero{padding-bottom:8px}
.eyebrow{
  font-size:.76rem; font-weight:750; letter-spacing:.12em; text-transform:uppercase;
  color:var(--accent); margin-bottom:10px;
}
.lead{font-size:1.06rem; color:var(--lead); max-width:640px}
.progress{
  display:flex; align-items:center; gap:14px; margin:1.6rem 0 .4rem;
  font-size:.9rem; color:var(--muted);
}
.bar{flex:1; height:8px; background:var(--bar-bg); border-radius:99px; overflow:hidden}
.bar span{display:block; height:100%; background:linear-gradient(90deg,#1d4ed8,#3b82f6); border-radius:99px}
.cards{display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; margin:1.2rem 0 2rem}
.card{
  border:1px solid var(--line); border-radius:12px; padding:16px 18px;
  background:var(--card); transition:border-color .15s, box-shadow .15s;
}
.card.ready:hover{border-color:var(--accent); box-shadow:0 6px 18px rgba(29,78,216,.08)}
.card h3{margin:0 0 4px; font-size:1.02rem}
.card p{margin:0; font-size:.88rem; color:var(--muted)}
.badge{
  display:inline-block; font-size:.7rem; font-weight:700; letter-spacing:.05em;
  text-transform:uppercase; border-radius:99px; padding:3px 9px; margin-bottom:10px;
}
.badge.ready{background:var(--min-bg); color:var(--min)}
.badge.soon{background:var(--badge-bg); color:var(--badge-ink)}
.card.soon{opacity:.72}
.plan-table td:first-child{white-space:nowrap; font-weight:650; color:var(--accent)}
.note{
  background:var(--note-bg); border:1px solid var(--note-border); border-radius:10px;
  padding:14px 18px; font-size:.92rem; margin:1.2rem 0;
}
.actions{display:flex; flex-wrap:wrap; gap:10px; margin:1.4rem 0}
.btn{
  display:inline-block; padding:10px 16px; border-radius:9px; font-weight:650;
  font-size:.92rem; border:1px solid var(--line); background:var(--card); color:var(--ink);
}
.btn.primary{background:var(--accent); border-color:var(--accent); color:var(--btn-ink)}
.btn.primary:hover{background:var(--accent-strong); text-decoration:none}

/* site search */
.search{position:relative; max-width:640px; margin:1.4rem 0 .2rem}
.search-box{
  display:flex; align-items:center; gap:10px; padding:9px 14px;
  border:1.5px solid var(--line); border-radius:12px; background:var(--card);
  transition:border-color .15s, box-shadow .15s;
}
.search-box:focus-within{border-color:var(--accent); box-shadow:0 0 0 3px var(--accent-soft)}
.search-icon{flex:none; color:var(--muted)}
.search-box:focus-within .search-icon{color:var(--accent)}
.search-input{
  flex:1; min-width:0; border:0; outline:0; background:transparent;
  color:var(--ink); font:inherit; font-size:1rem; line-height:1.4; padding:2px 0;
}
.search-input::placeholder{color:var(--muted); opacity:.85}
.search-kbd{
  flex:none; font:inherit; font-size:.72rem; font-weight:650; color:var(--muted);
  border:1px solid var(--line); border-bottom-width:2px; border-radius:5px;
  padding:1px 7px; background:var(--th-bg);
}
.search-results{
  position:absolute; left:0; right:0; top:calc(100% + 6px); z-index:80;
  margin:0; padding:6px; list-style:none; max-height:min(70vh, 460px); overflow-y:auto;
  background:var(--card); border:1px solid var(--line); border-radius:12px;
  box-shadow:0 12px 32px rgba(15,23,42,.18);
}
.search-results[hidden]{display:none}
.search-results li{margin:0}
.search-results a{display:block; padding:9px 12px; border-radius:8px; color:var(--ink)}
.search-results li.active a,.search-results a:hover{background:var(--accent-soft); text-decoration:none}
.search-results mark{background:var(--mark-bg); color:var(--mark-ink); border-radius:3px; padding:0 1px}
.sr-title{display:block; font-weight:650; font-size:.95rem; line-height:1.35}
.sr-meta{display:block; font-size:.78rem; color:var(--muted); margin-top:2px}
.sr-snippet{display:block; font-size:.82rem; color:var(--muted); line-height:1.45; margin-top:4px}
.search-empty{padding:10px 12px; font-size:.9rem; color:var(--muted)}

/* chapter audio player */
.chapter-audio{
  position:sticky; top:0; z-index:60; max-width:900px; margin:18px auto 0;
  background:var(--card); border:1px solid var(--line); border-radius:14px;
  padding:12px 18px 14px;
  box-shadow:0 1px 2px rgba(15,23,42,.06),0 10px 28px rgba(15,23,42,.12);
}
.ca-top{display:flex; align-items:center; gap:10px; margin-bottom:8px; flex-wrap:wrap}
.ca-badge{
  display:inline-block; font-size:.7rem; font-weight:750; letter-spacing:.05em;
  text-transform:uppercase; border-radius:99px; padding:3px 9px;
  background:var(--accent-soft); color:var(--accent); white-space:nowrap;
}
.ca-now{
  flex:1; min-width:120px; font-weight:650; font-size:.94rem;
  overflow:hidden; text-overflow:ellipsis; white-space:nowrap;
}
.ca-open{font-size:.8rem; white-space:nowrap}
.ca-controls{display:flex; align-items:center; gap:8px; flex-wrap:wrap}
.ca-btn{
  border:1px solid var(--line); background:var(--card); color:var(--ink);
  border-radius:8px; padding:7px 11px; font:inherit; font-weight:650; cursor:pointer;
}
.ca-btn:hover{border-color:var(--accent)}
.ca-btn.play{background:var(--accent); border-color:var(--accent); color:var(--btn-ink); min-width:42px}
.ca-track{
  border:1px solid var(--line); border-radius:8px; padding:7px 8px;
  background:var(--card); color:var(--ink); font:inherit; font-size:.84rem;
  max-width:340px;
}
#ca-seek{flex:1; min-width:120px; accent-color:var(--accent)}
.ca-time{
  font-size:.8rem; color:var(--muted); font-variant-numeric:tabular-nums;
  white-space:nowrap;
}
.ca-speed{
  border:1px solid var(--line); border-radius:8px; padding:7px 8px;
  background:var(--card); color:var(--ink); font:inherit; font-size:.8rem;
}

@media (max-width:700px){
  .page{margin:10px; padding:28px 20px 36px; border-radius:10px}
  .cards{grid-template-columns:1fr}
  .topbar{padding:12px 16px 0}
  .theme-toggle{right:12px; bottom:12px; padding:8px 12px; font-size:.78rem}
  html{scroll-padding-top:190px}
  .chapter-audio{margin:10px 10px 0; padding:10px 12px 12px; border-radius:10px}
  .ca-now{min-width:100%; order:3; white-space:normal}
  .ca-track{max-width:none; width:100%; order:2}
  #ca-seek{min-width:80px}
  .search-kbd{display:none}
}

@media print{
  @page{size:A4; margin:16mm 15mm}
  html[data-theme="dark"]{
    --ink:#1f2937; --muted:#6b7280; --accent:#1d4ed8;
    --line:#e5e7eb; --paper:#ffffff; --card:#ffffff;
    --min:#047857; --min-bg:#ecfdf5; --plus:#1d4ed8; --plus-bg:#eff6ff;
    --lead:#475569; --bar-bg:#e2e8f0; --badge-bg:#f1f5f9; --badge-ink:#64748b;
    --source-bg:#f8fafc; --source-border:#94a3b8; --source-ink:#64748b;
    --add-bg:#fff7ed; --add-border:#c2410c; --add-ink:#c2410c;
    --code-bg:#f1f5f9; --pre-bg:#f8fafc; --th-bg:#f8fafc;
    --note-bg:#fffbeb; --note-border:#fde68a;
    --btn-ink:#ffffff; --accent-strong:#1e40af;
    --mark-bg:#fde68a; --mark-ink:#1f2937;
  }
  body{background:#fff; font-size:11pt; line-height:1.5; color:#1f2937}
  .page{max-width:none; margin:0; padding:0; box-shadow:none; border-radius:0; background:#fff}
  .topbar,.footer,.no-print,.theme-toggle,.chapter-audio,.search{display:none!important}
  h1{font-size:20pt}
  h2{font-size:14pt; break-after:avoid}
  h3{break-after:avoid}
  p,li{orphans:3; widows:3}
  .callout,table,pre,blockquote{break-inside:avoid}
  a{color:inherit; text-decoration:none}
  .print-section{break-before:page}
  .print-section:first-of-type{break-before:auto}
}
"""


SEARCH_JS = r"""
(function(){
  var entries = window.__SEARCH_INDEX__ || [];
  var box = document.getElementById('site-search');
  var input = document.getElementById('search-input');
  var list = document.getElementById('search-results');
  if (!entries.length || !box || !input || !list) return;

  var MAX_RESULTS = 12;
  var results = [];
  var active = -1;

  function norm(s){
    return String(s || '').toLowerCase()
      .replace(/ё/g, 'е')
      .replace(/([a-zа-я])(\d)/g, '$1 $2')
      .replace(/[^a-zа-я0-9]+/g, ' ')
      .replace(/^\s+|\s+$/g, '');
  }

  function stem(t){
    return /^[а-яa-z]+$/.test(t) && t.length >= 5 ? t.slice(0, t.length - 2) : t;
  }

  function esc(s){
    return String(s).replace(/[&<>"']/g, function(c){
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
    });
  }

  var data = [];
  for (var i = 0; i < entries.length; i++) {
    var e = entries[i];
    var tn = norm(e.t);
    data.push({
      t: e.t, u: e.u, p: e.p, page: e.k === 'page',
      n: typeof e.n === 'number' ? e.n : null,
      tn: tn, tt: tn ? tn.split(' ') : [],
      sn: norm(e.q || ''),
      x: e.x || '', xl: String(e.x || '').toLowerCase().replace(/ё/g, 'е')
    });
  }

  function highlight(text, qt){
    var chunks = String(text).split(/([A-Za-zА-Яа-яЁё0-9]+)/);
    var out = '';
    for (var i = 0; i < chunks.length; i++) {
      var w = chunks[i];
      if (!w) continue;
      var wn = w.toLowerCase().replace(/ё/g, 'е');
      var hit = false;
      for (var j = 0; j < qt.length; j++) {
        var q = qt[j], st = stem(q);
        if (!q) continue;
        if (wn.indexOf(q) === 0 || (st !== q && wn.indexOf(st) === 0) || (q.length >= 3 && wn.indexOf(q) > 0)) {
          hit = true;
          break;
        }
      }
      out += hit ? '<mark>' + esc(w) + '</mark>' : esc(w);
    }
    return out;
  }

  function scoreTitle(d, qn, qt){
    if (/^[0-9]+$/.test(qn)) return d.n !== null && String(d.n) === qn ? 1000 : 0;
    var padded = ' ' + d.tn + ' ';
    var qp = ' ' + qn + ' ';
    var score = 0;
    if (d.tn === qn) score = 1000;
    else if (padded.indexOf(qp) === 1) score = 700;
    else if (padded.indexOf(qp) >= 0) score = 520;

    var sumQ = 0;
    for (var i = 0; i < qt.length; i++) {
      var q = qt[i], st = stem(q), best = 0;
      for (var j = 0; j < d.tt.length; j++) {
        var w = d.tt[j], qv = 0;
        if (w === q) qv = 6;
        else if (w.indexOf(q) === 0) qv = 4;
        else if (st !== q && w.indexOf(st) === 0) qv = 3;
        else if (q.length >= 3 && w.indexOf(q) > 0) qv = 2;
        if (qv > best) best = qv;
      }
      if (!best) { sumQ = -1; break; }
      sumQ += best;
    }
    if (sumQ > 0) {
      var ts = 260 + (sumQ / (qt.length * 6)) * 90;
      if (ts > score) score = ts;
    }
    if (!score) return 0;
    return score - Math.min(25, d.tn.length / 5);
  }

  function scoreText(d, qn, qt){
    if (qn.length < 3 || /^[0-9]+$/.test(qn)) return 0;
    var text = d.xl;
    if (!text) return 0;
    var found = 0;
    for (var i = 0; i < qt.length; i++) {
      var q = qt[i], st = stem(q);
      var needle = text.indexOf(q) >= 0 ? q : (st !== q && text.indexOf(st) >= 0 ? st : '');
      if (!needle) return 0;
      var pos = 0, c = 0;
      while ((pos = text.indexOf(needle, pos)) >= 0 && c < 5) { pos += needle.length; c++; }
      found += c;
    }
    var score = 60 + Math.min(20, found * 2);
    if (text.indexOf(qn) >= 0) score += 25;
    if (d.sn) {
      if ((' ' + d.sn + ' ').indexOf(' ' + qn + ' ') >= 0) score += 40;
      else {
        var allInSub = true;
        for (var j = 0; j < qt.length; j++) {
          var q2 = qt[j], st2 = stem(q2);
          if (d.sn.indexOf(q2) < 0 && (st2 === q2 || d.sn.indexOf(st2) < 0)) { allInSub = false; break; }
        }
        if (allInSub) score += 15;
      }
    }
    return score;
  }

  function search(raw){
    var qn = norm(raw);
    if (!qn) return { qn: '', qt: [], items: [] };
    var qt = qn.split(' ');
    var numberForm = /^(вопрос )?[0-9]+$/.test(qn);
    var out = [];
    for (var i = 0; i < data.length; i++) {
      var d = data[i];
      var s = scoreTitle(d, qn, qt);
      if (s > 0 && d.page) s *= 0.62;
      var kind = 'title';
      if (!s && !numberForm) { s = scoreText(d, qn, qt); kind = 'text'; }
      if (s > 0) out.push({ d: d, s: s, kind: kind, i: i });
    }
    out.sort(function(a, b){ return b.s - a.s || a.i - b.i; });
    var items = [], perPage = {};
    for (var k = 0; k < out.length && items.length < MAX_RESULTS; k++) {
      var it = out[k];
      if (it.kind === 'text') {
        perPage[it.d.p] = (perPage[it.d.p] || 0) + 1;
        if (perPage[it.d.p] > 3) continue;
      }
      items.push(it);
    }
    return { qn: qn, qt: qt, items: items };
  }

  function snippet(d, qn, qt){
    var x = d.x, xl = d.xl;
    var pos = xl.indexOf(qn), len = qn.length;
    if (pos < 0) {
      pos = -1;
      for (var i = 0; i < qt.length; i++) {
        var cands = [qt[i]], st = stem(qt[i]);
        if (st !== qt[i]) cands.push(st);
        for (var k = 0; k < cands.length; k++) {
          var p = xl.indexOf(cands[k]);
          if (p >= 0 && (pos < 0 || p < pos)) { pos = p; len = cands[k].length; }
        }
      }
    }
    if (pos < 0) return '';
    var start = Math.max(0, pos - 55);
    var end = Math.min(x.length, pos + len + 75);
    if (start > 0) {
      var sp = x.indexOf(' ', start);
      if (sp >= 0 && sp < pos) start = sp + 1;
    }
    if (end < x.length) {
      var sp2 = x.lastIndexOf(' ', end);
      if (sp2 > pos + len) end = sp2;
    }
    var frag = x.slice(start, end);
    return (start > 0 ? '… ' : '') + highlight(frag, qt) + (end < x.length ? ' …' : '');
  }

  function optionItems(){
    return list.querySelectorAll('li[role="option"]');
  }

  function setActive(i, scroll){
    var items = optionItems();
    if (!items.length) { active = -1; return; }
    active = ((i % items.length) + items.length) % items.length;
    for (var k = 0; k < items.length; k++) {
      var on = k === active;
      items[k].classList.toggle('active', on);
      items[k].setAttribute('aria-selected', on ? 'true' : 'false');
    }
    input.setAttribute('aria-activedescendant', items[active].id);
    if (scroll && items[active].scrollIntoView) items[active].scrollIntoView({block: 'nearest'});
  }

  function close(){
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
  }

  function render(){
    var res = search(input.value);
    results = res.items;
    if (!res.qn) {
      active = -1;
      list.innerHTML = '';
      close();
      return;
    }
    if (!results.length) {
      active = -1;
      list.innerHTML = '<li class="search-empty" role="presentation">Ничего не найдено. Попробуйте другое слово или номер вопроса.</li>';
      list.hidden = false;
      input.setAttribute('aria-expanded', 'true');
      input.removeAttribute('aria-activedescendant');
      return;
    }
    var html = '';
    for (var i = 0; i < results.length; i++) {
      var r = results[i], d = r.d;
      var sub = r.kind === 'text' ? snippet(d, res.qn, res.qt) : '';
      html += '<li role="option" id="search-opt-' + i + '" aria-selected="false">' +
        '<a href="' + esc(d.u) + '" tabindex="-1">' +
        '<span class="sr-title">' + highlight(d.t, res.qt) + '</span>' +
        '<span class="sr-meta">' + esc(d.p) + (r.kind === 'text' ? ' · найдено в тексте' : '') + '</span>' +
        (sub ? '<span class="sr-snippet">' + sub + '</span>' : '') +
        '</a></li>';
    }
    list.innerHTML = html;
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
    list.scrollTop = 0;
    setActive(0, false);
  }

  input.addEventListener('input', render);
  input.addEventListener('focus', function(){
    if (input.value) render();
  });
  input.addEventListener('keydown', function(ev){
    if (ev.key === 'ArrowDown') {
      ev.preventDefault();
      if (list.hidden) { if (input.value) render(); }
      else setActive(active + 1, true);
    } else if (ev.key === 'ArrowUp') {
      ev.preventDefault();
      if (!list.hidden) setActive(active - 1, true);
    } else if (ev.key === 'Enter') {
      if (!list.hidden && results.length) {
        ev.preventDefault();
        window.location.href = results[active >= 0 ? active : 0].d.u;
      }
    } else if (ev.key === 'Escape') {
      if (!list.hidden) { ev.preventDefault(); close(); }
      else { input.blur(); }
    }
  });

  list.addEventListener('mouseover', function(ev){
    var t = ev.target;
    while (t && t !== list && !(t.getAttribute && t.getAttribute('role') === 'option')) t = t.parentNode;
    if (!t || t === list) return;
    var items = optionItems();
    for (var k = 0; k < items.length; k++) {
      if (items[k] === t) { if (k !== active) setActive(k, false); break; }
    }
  });

  document.addEventListener('click', function(ev){
    if (!list.hidden && !box.contains(ev.target)) close();
  });

  document.addEventListener('keydown', function(ev){
    var t = ev.target || {};
    var tag = (t.tagName || '').toLowerCase();
    var typing = tag === 'input' || tag === 'textarea' || tag === 'select' || t.isContentEditable;
    if ((ev.ctrlKey || ev.metaKey) && (ev.code === 'KeyK' || ev.key === 'k' || ev.key === 'K')) {
      ev.preventDefault();
      input.focus();
      input.select();
    } else if (ev.code === 'Slash' && !typing && !ev.ctrlKey && !ev.metaKey && !ev.altKey) {
      ev.preventDefault();
      input.focus();
    }
  });
})();
"""


CHAPTER_AUDIO_JS = r"""
(function(){
  var data = window.__CHAPTER_AUDIO__;
  if (!data || !data.tracks || !data.tracks.length) return;

  var audio = document.getElementById('ca-audio');
  var playBtn = document.getElementById('ca-play');
  var prevBtn = document.getElementById('ca-prev');
  var nextBtn = document.getElementById('ca-next');
  var select = document.getElementById('ca-track');
  var seek = document.getElementById('ca-seek');
  var timeEl = document.getElementById('ca-time');
  var nowEl = document.getElementById('ca-now');
  var speedEl = document.getElementById('ca-speed');
  var current = 0;
  var pendingTime = 0;
  var lastSaved = 0;
  var storageKey = 'exam-chapter-audio-' + data.chapter;

  function fmt(sec){
    if (!isFinite(sec) || sec < 0) sec = 0;
    sec = Math.floor(sec);
    var m = Math.floor(sec / 60), s = sec % 60;
    return m + ':' + (s < 10 ? '0' : '') + s;
  }

  function save(){
    try {
      localStorage.setItem(storageKey, JSON.stringify({
        track: current,
        time: audio.currentTime || 0
      }));
    } catch(e){}
  }

  function restoreState(){
    try {
      var raw = localStorage.getItem(storageKey);
      if (!raw) return {track: 0, time: 0};
      var s = JSON.parse(raw);
      var track = Number(s.track);
      if (!isFinite(track)) track = 0;
      track = Math.max(0, Math.min(data.tracks.length - 1, track));
      return {track: track, time: Number(s.time) || 0};
    } catch(e){
      return {track: 0, time: 0};
    }
  }

  function setActive(){
    select.value = String(current);
    nowEl.textContent = data.tracks[current].title;
  }

  function load(i, autoplay, scroll){
    current = (i + data.tracks.length) % data.tracks.length;
    var track = data.tracks[current];
    audio.src = track.file;
    audio.load();
    pendingTime = 0;
    setActive();
    if (scroll && track.anchor) {
      var el = document.getElementById(track.anchor);
      if (el) el.scrollIntoView({behavior: 'smooth', block: 'start'});
    }
    if (autoplay) {
      var p = audio.play();
      if (p && p.catch) p.catch(function(){});
    }
  }

  function toggle(){
    if (!audio.src) {
      load(current, true, false);
      return;
    }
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
    var duration = audio.duration || data.tracks[current].duration || 0;
    timeEl.textContent = fmt(audio.currentTime) + ' / ' + fmt(duration);
    if (duration > 0) seek.value = String(Math.round(audio.currentTime / duration * 1000));
  }

  audio.addEventListener('loadedmetadata', function(){
    if (pendingTime > 0 && pendingTime < (audio.duration || 0) - 2) {
      audio.currentTime = pendingTime;
    }
    pendingTime = 0;
    updateTime();
  });

  audio.addEventListener('timeupdate', function(){
    updateTime();
    var now = Date.now();
    if (now - lastSaved > 3000) {
      lastSaved = now;
      save();
    }
  });

  audio.addEventListener('play', updatePlay);
  audio.addEventListener('pause', function(){ updatePlay(); save(); });
  audio.addEventListener('ended', function(){
    save();
    if (current < data.tracks.length - 1) {
      load(current + 1, true, true);
    } else {
      audio.currentTime = 0;
      updatePlay();
    }
  });

  playBtn.addEventListener('click', toggle);
  prevBtn.addEventListener('click', function(){
    if (audio.currentTime > 5) {
      audio.currentTime = 0;
    } else {
      load(current - 1, !audio.paused, true);
    }
  });
  nextBtn.addEventListener('click', function(){
    load(current + 1, !audio.paused, true);
  });
  select.addEventListener('change', function(){
    load(Number(select.value), true, true);
  });
  seek.addEventListener('input', function(){
    var duration = audio.duration || 0;
    if (duration > 0) audio.currentTime = Number(seek.value) / 1000 * duration;
  });
  speedEl.addEventListener('change', function(){
    audio.playbackRate = parseFloat(speedEl.value);
    try { localStorage.setItem('exam-audio-speed', speedEl.value); } catch(e){}
  });
  window.addEventListener('beforeunload', save);

  try {
    var speed = localStorage.getItem('exam-audio-speed');
    if (speed) {
      speedEl.value = speed;
      audio.playbackRate = parseFloat(speed);
    }
  } catch(e){}

  var saved = restoreState();
  load(saved.track, false, false);
  pendingTime = saved.time;
  updatePlay();
  updateTime();
})();
"""


VOICE_LABELS = {
    "svetlana": "Светлана",
    "dmitry": "Дмитрий",
    "andrew": "Эндрю",
    "ava": "Ава",
    "emma": "Эмма",
    "brian": "Брайан",
    "william": "Уильям",
    "giuseppe": "Джузеппе",
}


def load_audio_manifest() -> dict:
    path = BASE / "audio" / "manifest.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    chapters = {}
    for chapter in data.get("chapters", []):
        if isinstance(chapter, dict) and chapter.get("chapter"):
            chapters[chapter["chapter"]] = chapter
    return chapters


def build_chapter_player(stem: str, manifest: dict) -> str:
    data = manifest.get(stem)
    if not data or not data.get("tracks"):
        return ""

    tracks = []
    for track in data["tracks"]:
        title = track.get("title", "")
        anchor = ""
        question = re.match(r"Вопрос\s+(\d+)", title)
        if question:
            anchor = f"vopros-{question.group(1)}"
        elif title.lower().startswith("быстрое повторение"):
            anchor = "summary"
        file = track.get("file", "")
        if file and not file.startswith(("../", "http://", "https://")):
            file = "../" + file
        tracks.append(
            {
                "title": title,
                "file": file,
                "duration": float(track.get("duration", 0)),
                "anchor": anchor,
            }
        )

    voice = VOICE_LABELS.get(data.get("voice_short", ""), data.get("voice", ""))
    chapter_file = data.get("chapter_file", "")
    if chapter_file and not chapter_file.startswith(("../", "http://", "https://")):
        chapter_file = "../" + chapter_file
    download_link = (
        f'<a class="ca-open" href="{chapter_file}" download>Скачать MP3</a>'
        if chapter_file
        else ""
    )
    payload = {
        "chapter": stem,
        "voice": voice,
        "tracks": tracks,
    }
    payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    options = "".join(
        f'<option value="{idx}">{html.escape(track["title"])}</option>'
        for idx, track in enumerate(tracks)
    )
    first_title = html.escape(tracks[0]["title"]) if tracks else "Введение"

    return f"""
<div class="chapter-audio no-print" id="chapter-audio">
  <div class="ca-top">
    <span class="ca-badge">Аудио · {html.escape(voice)}</span>
    <span class="ca-now" id="ca-now">{first_title}</span>
    {download_link}
  </div>
  <div class="ca-controls">
    <button class="ca-btn" id="ca-prev" type="button" aria-label="Предыдущая">◀</button>
    <button class="ca-btn play" id="ca-play" type="button" aria-label="Играть">▶</button>
    <button class="ca-btn" id="ca-next" type="button" aria-label="Следующая">▶|</button>
    <select class="ca-track" id="ca-track" aria-label="Дорожка">{options}</select>
    <input id="ca-seek" type="range" min="0" max="1000" value="0" step="1" aria-label="Перемотка">
    <span class="ca-time" id="ca-time">0:00 / 0:00</span>
    <select class="ca-speed" id="ca-speed" aria-label="Скорость">
      <option value="0.75">0.75×</option>
      <option value="0.9">0.9×</option>
      <option value="1" selected>1×</option>
      <option value="1.15">1.15×</option>
      <option value="1.3">1.3×</option>
      <option value="1.5">1.5×</option>
    </select>
  </div>
  <audio id="ca-audio" preload="metadata"></audio>
</div>
<script>window.__CHAPTER_AUDIO__ = {payload_json};</script>
<script>{CHAPTER_AUDIO_JS}</script>
"""


def page_shell(
    title: str,
    subtitle: str,
    body: str,
    back_href: str | None,
    before_main: str = "",
) -> str:
    nav = ""
    if back_href:
        nav = (
            '<nav class="topbar">'
            f'<a href="{back_href}">← Все материалы</a>'
            f"<span>{html.escape(subtitle)}</span>"
            "</nav>"
        )
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
<meta http-equiv="Pragma" content="no-cache">
<meta http-equiv="Expires" content="0">
<title>{html.escape(title)} — Подготовка к экзамену по БД</title>
<script>
(function(){{
  try {{
    var t = localStorage.getItem('exam-theme');
    if (t !== 'light' && t !== 'dark') {{
      t = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    }}
    if (t === 'dark') {{
      document.documentElement.dataset.theme = 'dark';
      document.documentElement.style.colorScheme = 'dark';
    }}
  }} catch (e) {{}}
}})();
</script>
<style>{CSS}</style>
</head>
<body>
{nav}
{before_main}
<main class="page">
{body}
</main>
<footer class="footer">Подготовка к экзамену по базам данных · {date.today().year}</footer>
<button id="theme-toggle" class="theme-toggle no-print" type="button" aria-label="Включить тёмную тему">
  <span class="theme-icon" aria-hidden="true">☾</span>
  <span class="theme-label">Тёмная тема</span>
</button>
<script>
(function(){{
  var root = document.documentElement;
  var btn = document.getElementById('theme-toggle');
  if (!btn) return;
  var icon = btn.querySelector('.theme-icon');
  var label = btn.querySelector('.theme-label');
  var key = 'exam-theme';
  function isDark() {{ return root.dataset.theme === 'dark'; }}
  function render() {{
    var dark = isDark();
    root.style.colorScheme = dark ? 'dark' : 'light';
    icon.textContent = dark ? '☀' : '☾';
    label.textContent = dark ? 'Светлая тема' : 'Тёмная тема';
    btn.setAttribute('aria-label', dark ? 'Включить светлую тему' : 'Включить тёмную тему');
    btn.setAttribute('aria-pressed', dark ? 'true' : 'false');
  }}
  function save(t) {{
    try {{ localStorage.setItem(key, t); }} catch (e) {{}}
  }}
  btn.addEventListener('click', function(){{
    var next = isDark() ? 'light' : 'dark';
    if (next === 'dark') root.dataset.theme = 'dark';
    else delete root.dataset.theme;
    save(next);
    render();
  }});
  render();
}})();
</script>
</body>
</html>
"""


def build_page(
    md_file: Path,
    title: str,
    subtitle: str,
    audio_manifest: dict | None = None,
) -> None:
    source = md_file.read_text(encoding="utf-8")
    body = md_to_html(source, heading_ids=True)
    player = build_chapter_player(md_file.stem, audio_manifest or {})
    out = md_file.with_suffix(".html")
    out.write_text(
        page_shell(title, subtitle, body, "../index.html", before_main=player),
        encoding="utf-8",
    )
    print(f"  + {out.relative_to(BASE)}")


def build_search_index() -> list[dict]:
    """Плоский индекс разделов всех материалов для поиска на главной."""
    index: list[dict] = []
    for filename, title, subtitle in PAGES:
        md_file = MAT / filename
        if not md_file.exists():
            continue
        page_url = f"materials/{md_file.stem}.html"
        index.append(
            {
                "t": title,
                "u": page_url,
                "p": subtitle,
                "q": "",
                "n": None,
                "x": "",
                "k": "page",
            }
        )
        for sec in extract_sections(md_file.read_text(encoding="utf-8")):
            index.append(
                {
                    "t": sec["title"],
                    "u": f"{page_url}#{sec['anchor']}",
                    "p": title,
                    "q": subtitle,
                    "n": sec["num"],
                    "x": sec["text"],
                }
            )
    return index


def build_index(ready_count: int, audio_manifest: dict | None = None) -> None:
    cards = []
    for filename, title, subtitle in PAGES:
        exists = (MAT / filename).exists()
        cls = "card ready" if exists else "card soon"
        if audio_manifest and filename[:-3] in audio_manifest:
            subtitle = subtitle + " · аудио"
        badge = (
            '<span class="badge ready">Готово</span>'
            if exists
            else '<span class="badge soon">Скоро</span>'
        )
        link_open = f'<a class="{cls}" href="materials/{filename[:-3]}.html">' if exists else f'<div class="{cls}">'
        link_close = "</a>" if exists else "</div>"
        cards.append(
            f'{link_open}{badge}<h3>{html.escape(title)}</h3>'
            f"<p>{html.escape(subtitle)}</p>{link_close}"
        )

    plan_rows = "".join(
        f"<tr><td>{day}</td><td>{html.escape(text)}</td></tr>" for day, text in PLAN
    )
    total = len(PAGES)
    pct = round(ready_count / total * 100)

    body = f"""
<section class="hero">
  <div class="eyebrow">Экзамен через 2 недели · 1 вопрос + 1 задача</div>
  <h1>Подготовка к экзамену по базам данных</h1>
  <p class="lead">Полные ответы на 27 вопросов (Access не включён — его не будет на экзамене),
  разборы двух типов задач и план на 14 дней. Читать по 60–90 минут в день, отвечать вслух, задачи решать руками.</p>
  <div class="search" id="site-search">
    <div class="search-box">
      <svg class="search-icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false"><circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" stroke-width="2"/><path d="M20 20l-3.6-3.6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
      <input class="search-input" id="search-input" type="search" placeholder="Найти вопрос: «нормализация», «Вопрос 14», «3НФ»" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="go" role="combobox" aria-label="Поиск по вопросам и разделам" aria-expanded="false" aria-controls="search-results" aria-autocomplete="list" aria-haspopup="listbox">
      <kbd class="search-kbd" title="Нажмите / или Ctrl+K">/</kbd>
    </div>
    <ul class="search-results" id="search-results" role="listbox" aria-label="Результаты поиска" hidden></ul>
  </div>
  <div class="progress">
    <span>Готово {ready_count} из {total}</span>
    <div class="bar"><span style="width:{pct}%"></span></div>
    <span>{pct}%</span>
  </div>
  <div class="actions">
    <a class="btn primary" href="all.html">Печать всех материалов</a>
    <a class="btn" href="materials/00_shablon_otveta.html">Начать с шаблона ответа</a>
  </div>
</section>

<section>
  <h2 style="border-top:0;padding-top:0">Материалы</h2>
  <div class="cards">
    {''.join(cards)}
  </div>
</section>

<section>
  <h2>План на 14 дней</h2>
  <div class="table-wrap">
    <table class="plan-table">
      <thead><tr><th>День</th><th>Что делать</th></tr></thead>
      <tbody>{plan_rows}</tbody>
    </table>
  </div>
  <div class="note">
    <strong>Правило дня:</strong> 15 минут читаешь материал → 15 минут отвечаешь по памяти →
    30 минут практика → 10 минут карточки. Пропустил день — используй Д7 или Д14 как буфер,
    а не пытайся догнать всё сразу.
  </div>
</section>

<section>
  <h2>Как отвечать, если знаешь мало</h2>
  <ol>
    <li><strong>Определение.</strong> «По определению, это...»</li>
    <li><strong>Состав.</strong> «Можно выделить следующие компоненты...»</li>
    <li><strong>Механизм.</strong> «Это работает следующим образом...»</li>
    <li><strong>Пример.</strong> «Например...»</li>
    <li><strong>Вывод.</strong> «Таким образом...»</li>
  </ol>
  <p>Подробнее — в <a href="materials/00_shablon_otveta.html">шаблоне ответа</a>.</p>
</section>
"""
    search_index = build_search_index()
    search_json = json.dumps(search_index, ensure_ascii=False).replace("</", "<\\/")
    body += (
        f"<script>window.__SEARCH_INDEX__ = {search_json};</script>\n"
        f"<script>{SEARCH_JS}</script>\n"
    )
    out = BASE / "index.html"
    out.write_text(page_shell("Подготовка к экзамену по БД", "План и материалы", body, None), encoding="utf-8")
    print(f"  + {out.relative_to(BASE)} (поиск: {len(search_index)} разделов)")


def build_all() -> None:
    sections = []
    toc = []
    for filename, title, _subtitle in PAGES:
        md_file = MAT / filename
        if not md_file.exists():
            continue
        body = md_to_html(md_file.read_text(encoding="utf-8"))
        anchor = filename[:-3]
        toc.append(f'<li><a href="#{anchor}">{html.escape(title)}</a></li>')
        sections.append(
            f'<section class="print-section" id="{anchor}">{body}</section>'
        )

    body = (
        "<h1>Материалы к экзамену по базам данных</h1>"
        '<p class="lead">Основа — лекции. Дополнения помечены.</p>'
        f'<nav class="no-print"><h2 style="border-top:0;padding-top:0">Содержание</h2><ol>{"".join(toc)}</ol></nav>'
        + "".join(sections)
    )
    out = BASE / "all.html"
    out.write_text(page_shell("Все материалы", "Печатная версия", body, "index.html"), encoding="utf-8")
    print(f"  + {out.relative_to(BASE)}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    MAT.mkdir(exist_ok=True)
    print("Сборка HTML:")
    audio_manifest = load_audio_manifest()
    ready = 0
    for filename, title, subtitle in PAGES:
        md_file = MAT / filename
        if md_file.exists():
            build_page(md_file, title, subtitle, audio_manifest)
            ready += 1
    build_index(ready, audio_manifest)
    build_all()
    print(f"Готово: {ready} из {len(PAGES)} материалов.")


if __name__ == "__main__":
    main()
