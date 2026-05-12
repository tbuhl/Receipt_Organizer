from __future__ import annotations

import argparse
import base64
import copy
import csv
import hashlib
import io
import json
import os
import re
import shutil
import socket
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib import error, request


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
PDF_SUFFIXES = {".pdf"}
SUPPORTED_SUFFIXES = IMAGE_SUFFIXES | PDF_SUFFIXES
INDEX_VERSION = 1
CATEGORY_PROFILE = "danish-summerhouse-build-v6"
CATEGORY_TREE = {
    "grund-fundament-kloak": {
        "jordarbejde",
        "beton-cement",
        "fundamentblokke",
        "fundament-isolering",
        "armering",
        "sokkel",
        "draen-fugt",
        "kloak-afloeb",
        "sand-grus-sten",
        "radon",
        "andet",
    },
    "konstruktion-trae": {
        "trae-last",
        "spaer-bjaelker",
        "reglar-laegter",
        "stolper",
        "plader-osb-krydsfiner",
        "beslag-vinkler",
        "skruer-soem-befastning",
        "lim-fuge",
        "andet",
    },
    "tag": {
        "tagpap",
        "tagplader",
        "undertag",
        "tagrender-nedloeb",
        "stern-udhaeng",
        "inddaekning",
        "tagvinduer",
        "tagtilbehoer",
        "andet",
    },
    "isolering-klima": {
        "mineraluld",
        "papiruld",
        "dampspaerre",
        "vindspaerre",
        "tape-membran",
        "ventilation",
        "fugt-sikring",
        "andet",
    },
    "facade-vinduer-doere": {
        "facadebeklaedning",
        "trae-beskyttelse-maling",
        "vinduer",
        "yderdore",
        "inderdore",
        "lister-gerigter",
        "fugemasse",
        "andet",
    },
    "gulv-vaeg-loft": {
        "gips",
        "spartel-fuge",
        "maling-tapet",
        "gulvbraedder",
        "gulvunderlag",
        "klinker-fliser",
        "loftbeklaedning",
        "paneler-lister",
        "andet",
    },
    "el-belysning": {
        "kabler-roer",
        "stikkontakter-afbrydere",
        "eltavle-sikringer",
        "lamper",
        "udendoers-el",
        "varme-el",
        "elektriker-arbejde",
        "andet",
    },
    "vvs-bad-koekken": {
        "roer-fittings",
        "armaturer",
        "toilet-handvask",
        "bruser-bad",
        "vandvarmer",
        "koekkenelementer-bordplade",
        "hvidevarer",
        "vvs-arbejde",
        "andet",
    },
    "varme-energi": {
        "varmepumpe",
        "braendeovn-skorsten",
        "gulvvarme",
        "radiatorer",
        "termostater-styring",
        "solceller-batteri",
        "andet",
    },
    "vaerktoej-udstyr-forbrug": {
        "haandvaerktoej",
        "elvaerktoej",
        "maskinleje",
        "stiger-stillads",
        "sikkerhed-vaernemidler",
        "arbejdstoej",
        "klinger-bor-slib",
        "andet",
    },
    "have-udearealer": {
        "terrasse-braedder",
        "hegn-laage",
        "belaegning-fliser",
        "grus-sten-muld",
        "beplantning",
        "udendoers-belysning",
        "skur-opbevaring",
        "andet",
    },
    "transport-levering": {
        "levering-fragt",
        "trailer-leje",
        "braendstof",
        "parkering-broafgift",
        "affald-container",
        "andet",
    },
    "arbejde-service": {
        "toemrer-snedker",
        "murer",
        "elektriker",
        "vvs-montoer",
        "maler",
        "raadgivning-tegning",
        "byggesagsgebyr",
        "andet",
    },
    "inventar-rengoering": {
        "moebler",
        "gardiner-solafskaermning",
        "koekkengrej",
        "badtilbehoer",
        "rengoering",
        "opbevaring",
        "andet",
    },
    "andet": {"ukategoriseret"},
}
ALLOWED_CATEGORIES = set(CATEGORY_TREE)
IMPORTANT_TEXT_RE = re.compile(
    r"("
    r"total|subtotal|sum|amount|balance|"
    r"moms|vat|tax|belob|beløb|afgift|"
    r"dato|date|faktura|invoice|kvittering|bon|ordre|ordrenr|order|"
    r"betaling|betalt|payment|kort|card|visa|mastercard|"
    r"levering|fragt|rabat|"
    r"dkk|eur|usd|kr\b|"
    r"\d+[,.]\d{2}"
    r")",
    flags=re.IGNORECASE,
)

CATEGORY_GUIDE = """
The project is a Danish summerhouse build. Danish receipts/invoices may say
faktura, kvittering, bon, moms, belob/beløb, ialt/i alt, dato, varenr, antal,
stk, rabat, levering, fragt, betalt, betalingskort, Dankort, MobilePay.

Use exactly one category id and one matching subcategory id.

Categories/subcategories:
grund-fundament-kloak: jordarbejde, beton-cement, fundamentblokke, fundament-isolering, armering, sokkel, draen-fugt, kloak-afloeb, sand-grus-sten, radon, andet
konstruktion-trae: trae-last, spaer-bjaelker, reglar-laegter, stolper, plader-osb-krydsfiner, beslag-vinkler, skruer-soem-befastning, lim-fuge, andet
tag: tagpap, tagplader, undertag, tagrender-nedloeb, stern-udhaeng, inddaekning, tagvinduer, tagtilbehoer, andet
isolering-klima: mineraluld, papiruld, dampspaerre, vindspaerre, tape-membran, ventilation, fugt-sikring, andet
facade-vinduer-doere: facadebeklaedning, trae-beskyttelse-maling, vinduer, yderdore, inderdore, lister-gerigter, fugemasse, andet
gulv-vaeg-loft: gips, spartel-fuge, maling-tapet, gulvbraedder, gulvunderlag, klinker-fliser, loftbeklaedning, paneler-lister, andet
el-belysning: kabler-roer, stikkontakter-afbrydere, eltavle-sikringer, lamper, udendoers-el, varme-el, elektriker-arbejde, andet
vvs-bad-koekken: roer-fittings, armaturer, toilet-handvask, bruser-bad, vandvarmer, koekkenelementer-bordplade, hvidevarer, vvs-arbejde, andet
varme-energi: varmepumpe, braendeovn-skorsten, gulvvarme, radiatorer, termostater-styring, solceller-batteri, andet
vaerktoej-udstyr-forbrug: haandvaerktoej, elvaerktoej, maskinleje, stiger-stillads, sikkerhed-vaernemidler, arbejdstoej, klinger-bor-slib, andet
have-udearealer: terrasse-braedder, hegn-laage, belaegning-fliser, grus-sten-muld, beplantning, udendoers-belysning, skur-opbevaring, andet
transport-levering: levering-fragt, trailer-leje, braendstof, parkering-broafgift, affald-container, andet
arbejde-service: toemrer-snedker, murer, elektriker, vvs-montoer, maler, raadgivning-tegning, byggesagsgebyr, andet
inventar-rengoering: moebler, gardiner-solafskaermning, koekkengrej, badtilbehoer, rengoering, opbevaring, andet
andet: ukategoriseret

Common Danish building merchants include Bauhaus, Silvan, jem & fix, Harald
Nyborg, Stark, XL-Byg, Bygma, Davidsen, Fog, 10-4, LavprisVVS, BilligVVS,
AO, Solar, Watski, Sanistaal, Flügger, Dyrup, Jotun, IKEA, Elgiganten.

Classification hints:
- 110 mm muffe, afloeb, kloak, draen, roer in ground: grund-fundament-kloak / kloak-afloeb.
- Billigfundament, fundament, fundablokke, Jackopor, EPS under foundation, armeringsnet for slab/foundation: grund-fundament-kloak. Use fundament-isolering for Jackopor/EPS and armering for armeringsnet.
- Danfoss Icon, termostat, aktuator, gulvvarme: varme-energi / gulvvarme or termostater-styring.
- Ventilator, ventilation, udsugning: isolering-klima / ventilation.
- Sanitary, vaadrum/vadrum, bruser, vaadzone: vvs-bad-koekken / bruser-bad.
- Flisefix, klinker, fliser, niveauskrue: gulv-vaeg-loft / klinker-fliser.
- Fuge, fugemasse, fugebund, silicone: facade-vinduer-doere / fugemasse unless it clearly says vaadrum/bad.
- RAL, maling, spraymaling, traebeskyttelse, Dyrup, Jotun, Flugger: facade-vinduer-doere / trae-beskyttelse-maling or gulv-vaeg-loft / maling-tapet.
- Skruer, soem, beslag, vinkler, bolte: konstruktion-trae / skruer-soem-befastning or beslag-vinkler.
- Only use have-udearealer / skur-opbevaring when the receipt actually mentions skur, redskabsskur, opbevaring, or similar outdoor storage.
- If a receipt contains mixed line items, choose the category matching the largest amount or the clearest construction purpose.
"""

JSON_SCHEMA_HINT = """
Return only valid JSON:
{"merchant":null,"date":null,"time":null,"country":null,"currency":null,"total_amount":null,"tax_amount":null,"payment_method":null,"category":"andet","subcategory":"ukategoriseret","suggested_category":null,"suggested_subcategory":null,"items":[{"name":"item","quantity":1,"unit_price":null,"total_price":null,"category":"andet","subcategory":"ukategoriseret"}],"confidence":0.0,"notes":null,"raw_text":null}
"""


@dataclass
class PreparedReceipt:
    prompt: str
    images: list[str]
    input_mode: str
    page_count: int = 1
    text_chars: int = 0
    image_bytes: int = 0
    extracted_text: str | None = None


class OllamaClient:
    def __init__(
        self,
        host: str,
        model: str,
        timeout: int,
        num_ctx: int,
        num_predict: int,
    ) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.num_ctx = num_ctx
        self.num_predict = num_predict

    def recognize(self, prompt: str, images: list[str]) -> str:
        options: dict[str, Any] = {"temperature": 0}
        if self.num_ctx > 0:
            options["num_ctx"] = self.num_ctx
        if self.num_predict > 0:
            options["num_predict"] = self.num_predict

        payload: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "keep_alive": "10m",
            "options": options,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    **({"images": images} if images else {}),
                }
            ],
        }

        body = self._post_json("/api/chat", payload)
        if isinstance(body.get("message"), dict):
            content = body["message"].get("content")
            if isinstance(content, str):
                return content

        if isinstance(body.get("response"), str):
            return body["response"]

        raise RuntimeError(f"Unexpected Ollama response shape: {body}")

    def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(
            f"{self.host}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with request.urlopen(req, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"Ollama returned HTTP {exc.code}. Details: {detail}"
            ) from exc
        except error.URLError as exc:
            raise RuntimeError(
                f"Could not connect to Ollama at {self.host}. "
                "Start Ollama or pass --ollama-host."
            ) from exc
        except (TimeoutError, socket.timeout) as exc:
            raise RuntimeError(
                f"Timed out waiting for Ollama after {self.timeout} seconds. "
                "Try a smaller --image-max-side, smaller --pdf-text-limit, "
                "larger --timeout, or a smaller/faster model."
            ) from exc
        except json.JSONDecodeError as exc:
            raise RuntimeError("Ollama returned a non-JSON response.") from exc


def build_prompt(source_name: str, receipt_text: str | None = None) -> str:
    text_section = ""
    if receipt_text:
        text_section = f"\nReceipt text extracted from the PDF:\n{receipt_text}\n"

    return f"""
You are a careful Danish construction receipt extraction assistant.
Read the receipt named {source_name!r}. Extract visible facts only.
If a field is unreadable or absent, use null. Do not guess totals.
Use decimal numbers for amounts and a 0.0 to 1.0 confidence score.
Use at most 15 line items. Keep raw_text null unless a few short text lines are
needed to explain the extraction. Keep notes under 200 characters.
Classify the receipt for a summerhouse build. Prefer the most specific
building-material category. If a merchant sells many things, classify from the
actual purchased line items, not only the shop name.

{CATEGORY_GUIDE}

{JSON_SCHEMA_HINT}
{text_section}
""".strip()


def build_retry_prompt(source_name: str, receipt_text: str | None = None) -> str:
    text_section = ""
    if receipt_text:
        text_section = f"\nReceipt text:\n{receipt_text}\n"

    return f"""
Read the receipt named {source_name!r} again.
Return one compact valid JSON object only. No markdown, no explanation.
Set raw_text to null. Use at most 8 line items.
If you cannot read the receipt, still return JSON with null fields, category
"andet", subcategory "ukategoriseret", confidence 0.0, and a short notes value.

{CATEGORY_GUIDE}

{JSON_SCHEMA_HINT}
{text_section}
""".strip()


def build_json_repair_prompt(raw_response: str) -> str:
    clipped = raw_response[:5000]
    return f"""
Fix this malformed model output into one valid compact JSON object matching the
receipt schema. Keep visible values. Remove incomplete fields if necessary.
Return JSON only, no markdown.

Malformed output:
{clipped}
""".strip()


def iter_receipt_files(input_dir: Path) -> list[Path]:
    return sorted(
        path
        for path in input_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    )


def filter_receipt_files(files: list[Path], input_dir: Path, only_files: list[str] | None) -> list[Path]:
    if not only_files:
        return files

    resolved_input = input_dir.resolve()
    selected: set[Path] = set()
    selected_names: set[str] = set()
    for value in only_files:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = resolved_input / candidate
        selected.add(candidate.resolve())
        selected_names.add(Path(value).name.lower())

    return [
        path
        for path in files
        if path.resolve() in selected or path.name.lower() in selected_names
    ]


def prepare_receipt(path: Path, args: argparse.Namespace) -> PreparedReceipt:
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        image_b64, image_bytes = prepare_image_for_model(
            path,
            max_side=args.image_max_side,
            quality=args.image_quality,
            optimize=not args.no_image_optimize,
        )
        return PreparedReceipt(
            prompt=build_prompt(path.name),
            images=[image_b64],
            input_mode="image",
            image_bytes=image_bytes,
        )

    if suffix in PDF_SUFFIXES:
        pdf_full_text = (
            "" if args.force_pdf_images else extract_pdf_text(path, args.max_pdf_text_pages)
        )
        pdf_text = trim_text(pdf_full_text, args.pdf_text_limit)
        if pdf_text.strip() and len(pdf_text.strip()) >= args.min_pdf_text_chars:
            return PreparedReceipt(
                prompt=build_prompt(path.name, pdf_text),
                images=[],
                input_mode="pdf-text",
                page_count=count_pdf_pages(path),
                text_chars=len(pdf_text),
                extracted_text=pdf_full_text,
            )

        page_images, page_count = render_pdf_pages(
            path,
            max_pages=args.max_pdf_pages,
            dpi=args.pdf_dpi,
            max_side=args.image_max_side,
            quality=args.image_quality,
            optimize=not args.no_image_optimize,
        )
        return PreparedReceipt(
            prompt=build_prompt(path.name),
            images=[image for image, _size in page_images],
            input_mode="pdf-image",
            page_count=page_count,
            image_bytes=sum(size for _image, size in page_images),
        )

    raise ValueError(f"Unsupported file type: {path}")


def require_pymupdf() -> Any:
    try:
        import fitz  # type: ignore

        return fitz
    except ImportError as exc:
        raise RuntimeError(
            "PDF support needs PyMuPDF. Install dependencies with: "
            "python -m pip install -r requirements.txt"
        ) from exc


def count_pdf_pages(path: Path) -> int:
    fitz = require_pymupdf()
    with fitz.open(path) as document:
        return len(document)


def extract_pdf_text(path: Path, max_pages: int) -> str:
    fitz = require_pymupdf()
    chunks: list[str] = []
    with fitz.open(path) as document:
        for page_index in range(min(max_pages, len(document))):
            page = document.load_page(page_index)
            text = page.get_text("text", sort=True)
            if text:
                chunks.append(text)
    return "\n".join(chunks).strip()


def trim_text(text: str, limit: int) -> str:
    text = text.strip()
    if limit <= 0 or len(text) <= limit:
        return text

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return text[:limit]

    selected: list[str] = []
    seen: set[str] = set()

    def add_lines(candidates: list[str]) -> None:
        for line in candidates:
            if line not in seen:
                seen.add(line)
                selected.append(line)

    add_lines(lines[:18])
    add_lines([line for line in lines if IMPORTANT_TEXT_RE.search(line)])
    add_lines(lines[-18:])

    condensed = "\n".join(selected).strip()
    if len(condensed) <= limit:
        return condensed

    head_size = max(1, limit // 2)
    tail_size = max(1, limit - head_size)
    return (
        condensed[:head_size].rstrip()
        + "\n\n[... condensed PDF text trimmed ...]\n\n"
        + condensed[-tail_size:].lstrip()
    )


def render_pdf_pages(
    path: Path,
    max_pages: int,
    dpi: int,
    max_side: int,
    quality: int,
    optimize: bool,
) -> tuple[list[tuple[str, int]], int]:
    fitz = require_pymupdf()
    images: list[tuple[str, int]] = []
    with fitz.open(path) as document:
        page_count = len(document)
        scale = dpi / 72
        matrix = fitz.Matrix(scale, scale)
        for page_index in range(min(max_pages, page_count)):
            page = document.load_page(page_index)
            pixmap = page.get_pixmap(matrix=matrix, alpha=False)
            image_bytes = pixmap.tobytes("png")
            if optimize:
                image_bytes = optimize_image_bytes(image_bytes, max_side, quality)
            images.append((base64.b64encode(image_bytes).decode("ascii"), len(image_bytes)))
    return images, page_count


def base64_encode_file(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def prepare_image_for_model(
    path: Path,
    max_side: int,
    quality: int,
    optimize: bool,
) -> tuple[str, int]:
    if not optimize:
        data = path.read_bytes()
        return base64.b64encode(data).decode("ascii"), len(data)

    data = optimize_image_path(path, max_side, quality)
    return base64.b64encode(data).decode("ascii"), len(data)


def require_pillow() -> Any:
    try:
        from PIL import Image, ImageOps  # type: ignore

        return Image, ImageOps
    except ImportError as exc:
        raise RuntimeError(
            "Image optimization needs Pillow. Install dependencies with: "
            "python -m pip install -r requirements.txt"
        ) from exc


def optimize_image_path(path: Path, max_side: int, quality: int) -> bytes:
    Image, ImageOps = require_pillow()
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image)
        return encode_optimized_image(image, max_side, quality)


def optimize_image_bytes(data: bytes, max_side: int, quality: int) -> bytes:
    Image, ImageOps = require_pillow()
    with Image.open(io.BytesIO(data)) as image:
        image = ImageOps.exif_transpose(image)
        return encode_optimized_image(image, max_side, quality)


def encode_optimized_image(image: Any, max_side: int, quality: int) -> bytes:
    image = image.convert("RGB")
    if max_side > 0:
        image.thumbnail((max_side, max_side))

    output = io.BytesIO()
    image.save(
        output,
        format="JPEG",
        quality=max(30, min(95, quality)),
        optimize=True,
        progressive=True,
    )
    return output.getvalue()


def parse_model_json(raw: str) -> dict[str, Any]:
    candidates = [raw.strip()]

    fenced = re.search(r"```(?:json)?\s*(.*?)```", raw, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        candidates.append(fenced.group(1).strip())

    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidates.append(raw[start : end + 1])
    elif start != -1:
        candidates.append(raw[start:])

    last_error: Exception | None = None
    for candidate in candidates:
        for repaired in repair_json_candidates(candidate):
            try:
                parsed = json.loads(repaired)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError as exc:
                last_error = exc

    raise ValueError(f"Could not parse model JSON. Last error: {last_error}")


EXPECTED_RECEIPT_KEYS = {
    "merchant",
    "date",
    "total_amount",
    "tax_amount",
    "currency",
    "category",
    "subcategory",
    "items",
    "confidence",
}


def parse_and_validate_model_json(raw: str) -> dict[str, Any]:
    parsed = parse_model_json(raw)
    if not is_receipt_like_json(parsed):
        raise ValueError("Model returned JSON, but it does not match the receipt schema.")
    category = clean_string(parsed.get("category"))
    subcategory = clean_string(parsed.get("subcategory"))
    if not is_allowed_category_pair(category, subcategory):
        raise ValueError(
            f"Model returned an unknown category pair: {category!r} / {subcategory!r}."
        )
    return parsed


def is_receipt_like_json(parsed: dict[str, Any]) -> bool:
    if not all(key in parsed for key in ("category", "subcategory")):
        return False
    if "messages" in parsed and "model" in parsed:
        return False
    return True


def is_allowed_category_pair(category: str | None, subcategory: str | None) -> bool:
    if not category or category not in CATEGORY_TREE:
        return False
    if not subcategory:
        return False
    return subcategory in CATEGORY_TREE[category]


def repair_json_candidates(candidate: str) -> list[str]:
    candidate = candidate.strip()
    if not candidate:
        return [candidate]

    candidates = [candidate]
    candidates.append(re.sub(r",\s*([}\]])", r"\1", candidate))

    for field in ("raw_text", "notes"):
        removed = remove_truncated_string_field(candidate, field)
        if removed != candidate:
            candidates.append(removed)
            candidates.append(re.sub(r",\s*([}\]])", r"\1", removed))

    balanced = close_obvious_truncated_json(candidate)
    if balanced != candidate:
        candidates.append(balanced)
        candidates.append(re.sub(r",\s*([}\]])", r"\1", balanced))

    unique: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def remove_truncated_string_field(candidate: str, field: str) -> str:
    pattern = rf',\s*"{re.escape(field)}"\s*:\s*".*\Z'
    return re.sub(pattern, "}", candidate, flags=re.DOTALL)


def close_obvious_truncated_json(candidate: str) -> str:
    stack: list[str] = []
    in_string = False
    escape = False
    result_chars: list[str] = []

    for char in candidate:
        result_chars.append(char)
        if escape:
            escape = False
            continue
        if char == "\\" and in_string:
            escape = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if char == "{":
            stack.append("}")
        elif char == "[":
            stack.append("]")
        elif char in "}]":
            if stack and stack[-1] == char:
                stack.pop()

    if in_string:
        result_chars.append('"')

    while stack:
        result_chars.append(stack.pop())

    return "".join(result_chars)


def normalize_receipt(
    source_path: Path,
    prepared: PreparedReceipt | None,
    parsed: dict[str, Any] | None,
    raw_response: str | None,
    fingerprint: dict[str, Any] | None = None,
    error_message: str | None = None,
) -> dict[str, Any]:
    parsed = parsed or {}
    receipt = {
        "source_file": str(source_path),
        "source_name": source_path.name,
        "processed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "error" if error_message else "ok",
        "error": error_message,
        "input_mode": prepared.input_mode if prepared else None,
        "page_count": prepared.page_count if prepared else None,
        "text_chars": prepared.text_chars if prepared else 0,
        "image_bytes": prepared.image_bytes if prepared else 0,
        "merchant": clean_string(parsed.get("merchant")),
        "date": clean_string(parsed.get("date")),
        "time": clean_string(parsed.get("time")),
        "country": clean_string(parsed.get("country")),
        "currency": clean_string(parsed.get("currency")),
        "total_amount": number_or_none(parsed.get("total_amount")),
        "tax_amount": number_or_none(parsed.get("tax_amount")),
        "payment_method": clean_string(parsed.get("payment_method")),
        "category": clean_string(parsed.get("category")) or "andet",
        "subcategory": clean_string(parsed.get("subcategory")) or "ukategoriseret",
        "suggested_category": clean_string(parsed.get("suggested_category")),
        "suggested_subcategory": clean_string(parsed.get("suggested_subcategory")),
        "items": normalize_items(parsed.get("items")),
        "confidence": confidence_or_none(parsed.get("confidence")),
        "notes": clean_string(parsed.get("notes")),
        "raw_text": clean_string(parsed.get("raw_text")),
        "raw_model_prompt": prepared.prompt if prepared else None,
        "raw_model_response": raw_response,
        "organized_path": None,
        "project": None,
        "category_profile": CATEGORY_PROFILE,
        "skipped": False,
        "skip_reason": None,
    }
    if fingerprint:
        receipt.update(fingerprint)
    return receipt


def clean_string(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return str(value).strip() or None


def number_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        parsed = parse_danish_amount(value)
        if parsed is not None:
            return parsed
    return None


def confidence_or_none(value: Any) -> float | None:
    number = number_or_none(value)
    if number is None:
        return None
    return max(0.0, min(1.0, number))


def first_regex(pattern: str, text: str, flags: int = re.IGNORECASE | re.MULTILINE) -> str | None:
    match = re.search(pattern, text, flags)
    if not match:
        return None
    return clean_string(match.group(1))


def parse_danish_amount(value: str | None) -> float | None:
    if not value:
        return None
    normalized = value.strip()
    normalized = re.sub(r",\s*-\s*$", ",00", normalized)
    cleaned = re.sub(r"[^0-9,.\-]", "", normalized)
    if not cleaned:
        return None
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def deterministic_receipt_from_text(text: str) -> dict[str, Any]:
    merchant = detect_merchant(text)
    if not merchant:
        merchant = first_regex(r"^\s*([^\n]+?(?:ApS|A/S|A\.S\.|IVS|I/S|\.dk|BAUHAUS|Biltema|Silvan|Stark|Bygma|Davidsen|XL-Byg|Harald Nyborg|jem\s*&\s*fix)[^\n]*)", text)
    if merchant:
        merchant = re.split(r"\s{2,}", merchant, maxsplit=1)[0].strip()
    if merchant and merchant.upper() in {"FAKTURA", "KVITTERING", "BON"}:
        merchant = None

    date = first_regex(
        r"(?:faktura\s*dato|ordre\s*dato|lev\.dato|dato|date)\s*[:.\s/]*([0-9]{1,2}[-./][0-9]{1,2}[-./][0-9]{2,4})",
        text,
    )
    if not date:
        date = first_regex(r"\((\d{1,2}/\d{1,2}/\d{2,4})\)", text)
    currency = (
        "DKK"
        if re.search(r"\b(?:DKK|kr\.?|kroner|moms|Danmark)\b", text, re.IGNORECASE)
        else None
    )
    total_amount = extract_total_amount(text)
    tax_amount = extract_tax_amount(text)
    payment_method = first_regex(r"(?:betalingsmetode|betalingsform)\s*[:.]?\s*([^\n]+)", text)
    category, subcategory = categorize_text_heuristic(text)

    items = extract_text_items(text, category, subcategory)
    return {
        "merchant": merchant,
        "date": normalize_date_string(date),
        "time": first_regex(r"\b([0-2]?\d:[0-5]\d)\b", text),
        "country": "DK" if re.search(r"\bDanmark\b|\bDK\b", text, re.IGNORECASE) else None,
        "currency": currency,
        "total_amount": total_amount,
        "tax_amount": tax_amount,
        "payment_method": payment_method,
        "category": category,
        "subcategory": subcategory,
        "suggested_category": None,
        "suggested_subcategory": None,
        "items": items,
        "confidence": 0.75 if total_amount is not None else 0.55,
        "notes": "Extracted from PDF text.",
        "raw_text": None,
    }


AMOUNT_RE = r"((?:\d{1,3}(?:[. ]\d{3})+|\d+)(?:,\d{2}|,\s*-))"


def detect_merchant(text: str) -> str | None:
    lowered = text.lower()
    if "billigfundament.dk" in lowered:
        return "Billigfundament.dk ApS"
    if "10-4.dk" in lowered or "varde ny tømmerhandel" in lowered or "varde ny tommerhandel" in lowered:
        return "10-4 / Varde Ny Tømmerhandel"
    if "lavprisvvs.dk" in lowered or "lavpris vvs" in lowered:
        return "Lavpris VVS"
    if "bedst-billigst.dk" in lowered or "bedst og billigst" in lowered:
        return "Bedst & Billigst"
    known = [
        "Lavpris VVS",
        "BilligVVS",
        "BAUHAUS",
        "Biltema",
        "Silvan",
        "Stark",
        "Bygma",
        "Davidsen",
        "XL-Byg",
        "Harald Nyborg",
        "jem & fix",
    ]
    for merchant in known:
        if merchant.lower() in lowered:
            return merchant
    return None


def extract_total_amount(text: str) -> float | None:
    table_total = extract_moms_table_amount(text, "total")
    if table_total is not None:
        return table_total

    for line in text.splitlines():
        line_lower = line.lower()
        if "subtotal" in line_lower:
            continue
        if not re.search(r"\b(total|totalbeløb|totalbelob)\b", line_lower):
            continue
        amounts = re.findall(AMOUNT_RE, line)
        if amounts:
            return parse_danish_amount(amounts[0])

    for line in text.splitlines():
        line_lower = line.lower()
        if "subtotal" in line_lower or "moms" in line_lower or "vat" in line_lower:
            continue
        if not re.search(r"\b(i alt|ialt)\b", line_lower):
            continue
        amounts = re.findall(AMOUNT_RE, line)
        if amounts:
            return parse_danish_amount(amounts[0])
    return None


def extract_tax_amount(text: str) -> float | None:
    table_tax = extract_moms_table_amount(text, "tax")
    if table_tax is not None:
        return table_tax

    for line in text.splitlines():
        line_lower = line.lower()
        if not re.search(r"\b(moms|momsbeløb|momsbelob|vat)\b", line_lower):
            continue
        if "inkl. moms" in line_lower or "inkl moms" in line_lower:
            continue
        amounts = re.findall(AMOUNT_RE, line)
        if amounts:
            return parse_danish_amount(amounts[-1])
    return None


def extract_moms_table_amount(text: str, field: str) -> float | None:
    lines = [line.strip() for line in text.splitlines()]
    for index, line in enumerate(lines):
        line_lower = line.lower()
        has_amount_table = (
            ("momsgrundlag" in line_lower and "total" in line_lower)
            or (
                ("nettobeløb" in line_lower or "nettobelob" in line_lower)
                and ("totalbeløb" in line_lower or "totalbelob" in line_lower)
            )
        )
        if not has_amount_table:
            continue
        for following in lines[index + 1 : index + 5]:
            amounts = re.findall(AMOUNT_RE, following)
            if len(amounts) >= 3:
                return parse_danish_amount(amounts[-1] if field == "total" else amounts[-2])
    return None


def normalize_date_string(value: str | None) -> str | None:
    if not value:
        return None
    match = re.match(r"^\s*(\d{1,2})[-./](\d{1,2})[-./](\d{2,4})\s*$", value)
    if not match:
        return value

    first, second, year = match.groups()
    if len(year) == 2:
        year = "20" + year

    first_number = int(first)
    second_number = int(second)
    if first_number > 12:
        day, month = first_number, second_number
    elif second_number > 12:
        month, day = first_number, second_number
    else:
        day, month = first_number, second_number
    return f"{int(year):04d}-{month:02d}-{day:02d}"


def categorize_text_heuristic(text: str) -> tuple[str, str]:
    lower = text.lower()
    checks: list[tuple[str, str, list[str]]] = [
        (
            "grund-fundament-kloak",
            "fundamentblokke",
            ["leca termblok", "termblok", "fundablok", "fundamentblok"],
        ),
        (
            "grund-fundament-kloak",
            "fundament-isolering",
            ["billigfundament", "jackopor", "eps 80", "eps 150", "fundament"],
        ),
        ("grund-fundament-kloak", "armering", ["armeringsnet", "armering"]),
        ("tag", "tagrender-nedloeb", ["plastmo", "tagrende", "tagrender", "nedløb", "nedloeb"]),
        ("vvs-bad-koekken", "roer-fittings", ["pex rør", "pex roer", "tigris", "ijoint", "overgangsnippel"]),
        ("grund-fundament-kloak", "kloak-afloeb", ["afløb", "afloeb", "kloak", "110mm", "muffe", "opføringsrør", "opfoeringsroer"]),
        ("varme-energi", "gulvvarme", ["gulvvarme", "danfoss icon", "aktuator"]),
        ("varme-energi", "termostater-styring", ["danfoss", "telestat", "termostat", "aktuator"]),
        ("isolering-klima", "ventilation", ["ventilator", "ventilation", "udsugning"]),
        ("vvs-bad-koekken", "bruser-bad", ["vådrum", "vaadrum", "vadrum", "sanitary", "bruser"]),
        ("gulv-vaeg-loft", "klinker-fliser", ["flisefix", "klinker", "fliser", "niveauskrue"]),
        ("facade-vinduer-doere", "vinduer", ["vindue", "vinduer", "bedst-billigst"]),
        ("facade-vinduer-doere", "trae-beskyttelse-maling", ["ral", "maling", "træbeskyttelse", "traebeskyttelse"]),
        ("konstruktion-trae", "skruer-soem-befastning", ["skrue", "skruer", "søm", "soem", "bolt"]),
        ("konstruktion-trae", "spaer-bjaelker", ["spærtræ", "spaertrae", "spær", "spaer", "c18/24"]),
        ("tag", "tagtilbehoer", ["tagspær", "tagspaer"]),
    ]
    for category, subcategory, needles in checks:
        if any(needle in lower for needle in needles):
            return category, subcategory
    return "andet", "ukategoriseret"


def extract_text_items(text: str, category: str, subcategory: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    previous_text_line = ""
    for line in text.splitlines():
        if len(items) >= 15:
            break
        stripped = line.strip()
        if not stripped:
            continue
        if is_non_item_line(stripped):
            continue
        if not re.search(AMOUNT_RE, stripped, re.IGNORECASE):
            if not re.search(r"subtotal|total|moms|forsendelse|fragt|faktura|adresse", stripped, re.IGNORECASE):
                previous_text_line = stripped
            continue
        if re.search(r"subtotal|total|moms|momsgrundlag|forsendelse|fragt|betalingsmetode", stripped, re.IGNORECASE):
            continue
        amounts = re.findall(AMOUNT_RE, stripped, re.IGNORECASE)
        name = stripped.split(amounts[0], 1)[0].strip(" -") if amounts else stripped
        name = re.sub(r"\s{2,}", " ", name).strip()
        if previous_text_line and should_prefix_previous_line(previous_text_line, name):
            name = f"{previous_text_line} {name}".strip()
        if not name:
            continue
        total_price = parse_danish_amount(amounts[-1]) if amounts else None
        quantity = extract_quantity_from_item_line(stripped, amounts)
        unit_price = parse_danish_amount(amounts[-2]) if len(amounts) >= 3 else None
        items.append(
            {
                "name": name[:120],
                "quantity": quantity,
                "unit_price": unit_price,
                "total_price": total_price,
                "category": category,
                "subcategory": subcategory,
            }
        )
    return items


def is_non_item_line(line: str) -> bool:
    return bool(
        re.search(
            r"@|https?://|gmail|google\.com|\bkl\.\s*\d|dato|lev\.dato|faktura nr|sidenr|telefon|tlf|cvr|adresse",
            line,
            re.IGNORECASE,
        )
        or re.search(r"\bordre\s*#", line, re.IGNORECASE)
    )


def should_prefix_previous_line(previous_line: str, item_name: str) -> bool:
    if is_non_item_line(previous_line):
        return False
    if len(previous_line) > 80:
        return False
    if re.search(r"subtotal|total|moms|fragt|forsendelse", previous_line, re.IGNORECASE):
        return False
    return len(item_name) < 45 or previous_line.endswith("-")


def extract_quantity_from_item_line(line: str, amounts: list[str]) -> float | None:
    if len(amounts) >= 3:
        return parse_danish_amount(amounts[0])
    first_amount = amounts[0] if amounts else ""
    before_amount = line.split(first_amount, 1)[0]
    matches = re.findall(r"\b(\d+(?:[,.]\d+)?)\s*(?:stk|mtr|m2|m²|pk|pak|meter)?\b", before_amount, re.IGNORECASE)
    if not matches:
        return None
    return parse_danish_amount(matches[-1])


def normalize_items(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []

    items: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        items.append(
            {
                "name": clean_string(item.get("name")),
                "quantity": number_or_none(item.get("quantity")),
                "unit_price": number_or_none(item.get("unit_price")),
                "total_price": number_or_none(item.get("total_price")),
                "category": clean_string(item.get("category")) or "andet",
                "subcategory": clean_string(item.get("subcategory")) or "ukategoriseret",
            }
        )
    return items


def organize_copy(
    source_path: Path,
    receipt: dict[str, Any],
    organized_dir: Path,
    project: str | None,
) -> Path:
    target_dir = category_target_dir(organized_dir, receipt, project)
    target_dir.mkdir(parents=True, exist_ok=True)
    candidate = target_dir / source_path.name
    expected_sha256 = receipt.get("source_sha256")
    if candidate.exists() and expected_sha256 and file_sha256(candidate) == expected_sha256:
        return candidate

    target = reusable_or_unique_target_path(candidate, expected_sha256)
    shutil.copy2(source_path, target)
    return target


def category_target_dir(organized_dir: Path, receipt: dict[str, Any], project: str | None) -> Path:
    parts = [organized_dir]
    if project:
        parts.append(Path(slugify(project, "project")))
    parts.extend(
        [
            Path(slugify(receipt.get("category"), "andet")),
            Path(slugify(receipt.get("subcategory"), "ukategoriseret")),
        ]
    )
    return Path(*parts)


def reusable_or_unique_target_path(path: Path, expected_sha256: str | None) -> Path:
    if path.exists() and expected_sha256 and file_sha256(path) == expected_sha256:
        return path
    if not path.exists():
        return path

    counter = 2
    while True:
        candidate = path.with_name(f"{path.stem}-{counter}{path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def slugify(value: Any, fallback: str) -> str:
    text = clean_string(value) or fallback
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return text or fallback


def file_fingerprint(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "source_sha256": file_sha256(path),
        "source_size": stat.st_size,
        "source_mtime": datetime.fromtimestamp(stat.st_mtime)
        .astimezone()
        .isoformat(timespec="seconds"),
    }


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_index(index_path: Path) -> dict[str, Any]:
    if not index_path.exists():
        return {"version": INDEX_VERSION, "files": {}}

    try:
        parsed = json.loads(index_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"version": INDEX_VERSION, "files": {}}

    files = parsed.get("files")
    if not isinstance(files, dict):
        files = {}

    return {
        "version": parsed.get("version", INDEX_VERSION),
        "updated_at": parsed.get("updated_at"),
        "files": files,
    }


def save_index(index_path: Path, index: dict[str, Any]) -> None:
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index["version"] = INDEX_VERSION
    index["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")


def cached_receipt_for_run(
    cached: dict[str, Any],
    source_path: Path,
    fingerprint: dict[str, Any],
    project: str | None,
) -> dict[str, Any]:
    receipt = copy.deepcopy(cached)
    receipt.update(fingerprint)
    receipt["source_file"] = str(source_path)
    receipt["source_name"] = source_path.name
    receipt["project"] = project
    receipt["category_profile"] = CATEGORY_PROFILE
    receipt["skipped"] = True
    receipt["skip_reason"] = "already_understood"
    return receipt


def cache_status(cached: dict[str, Any] | None) -> str:
    if not cached:
        return "new"
    if cached.get("status") == "ok" and cached.get("category_profile") == CATEGORY_PROFILE:
        return "cached-ok"
    if cached.get("status") == "ok":
        return "cached-old-category-profile"
    return "cached-error"


def can_reuse_cached_receipt(cached: dict[str, Any] | None, reprocess: bool) -> bool:
    return (
        bool(cached)
        and not reprocess
        and cached.get("status") == "ok"
        and cached.get("category_profile") == CATEGORY_PROFILE
    )


def write_outputs(results: list[dict[str, Any]], output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)

    json_path = output_dir / "receipts.json"
    csv_path = output_dir / "receipts.csv"

    json_path.write_text(
        json.dumps({"count": len(results), "receipts": results}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    fieldnames = [
        "source_name",
        "project",
        "category_profile",
        "status",
        "skipped",
        "merchant",
        "date",
        "category",
        "subcategory",
        "suggested_category",
        "suggested_subcategory",
        "total_amount",
        "currency",
        "confidence",
        "input_mode",
        "image_bytes",
        "organized_path",
        "source_sha256",
        "error",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for receipt in results:
            writer.writerow({field: receipt.get(field) for field in fieldnames})

    return json_path, csv_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read receipt images/PDFs with a local Ollama model and organize them by category.",
    )
    parser.add_argument("--input-dir", default="receipts", help="Directory containing receipt files.")
    parser.add_argument("--output-dir", default="output", help="Directory for JSON and CSV results.")
    parser.add_argument(
        "--organized-dir",
        default="organized",
        help="Directory where categorized receipt copies are placed.",
    )
    parser.add_argument(
        "--project",
        default=None,
        help="Optional project/trip/build tag, for example: build-project or paris-2026.",
    )
    parser.add_argument(
        "--index-file",
        default=None,
        help="Persistent processed-file index. Default: <output-dir>/receipt_index.json.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("RECEIPT_MODEL", "gemma4"),
        help="Local Ollama model name. Default: gemma4 or RECEIPT_MODEL.",
    )
    parser.add_argument(
        "--ollama-host",
        default=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
        help="Ollama host URL.",
    )
    parser.add_argument("--timeout", type=int, default=240, help="Ollama request timeout in seconds.")
    parser.add_argument(
        "--num-ctx",
        type=int,
        default=2048,
        help="Ollama context window. Smaller is usually faster for receipts. Use 0 for model default.",
    )
    parser.add_argument(
        "--num-predict",
        type=int,
        default=1600,
        help="Maximum output tokens from Ollama. Use 0 for model default.",
    )
    parser.add_argument(
        "--model-retries",
        type=int,
        default=1,
        help="Retry the model this many times when it returns empty or invalid JSON.",
    )
    parser.add_argument(
        "--no-json-repair",
        action="store_true",
        help="Disable a text-only repair call for malformed model JSON.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Process only the first N files.")
    parser.add_argument(
        "--only-file",
        action="append",
        default=None,
        help="Process only this file path or file name. Repeat for multiple receipts.",
    )
    parser.add_argument(
        "--rerun-file",
        action="append",
        default=None,
        help="Process only this file path or file name and force it to run again. Repeat for multiple receipts.",
    )
    parser.add_argument("--max-pdf-pages", type=int, default=4, help="Maximum PDF pages to read/render.")
    parser.add_argument(
        "--max-pdf-text-pages",
        type=int,
        default=20,
        help="Maximum PDF pages to read as text before falling back to rendered images.",
    )
    parser.add_argument("--pdf-dpi", type=int, default=120, help="DPI used when rendering scanned PDFs.")
    parser.add_argument(
        "--image-max-side",
        type=int,
        default=1200,
        help="Resize receipt images so the longest side is at most this many pixels. Use 0 to keep size.",
    )
    parser.add_argument(
        "--image-quality",
        type=int,
        default=78,
        help="JPEG quality for optimized images sent to the model.",
    )
    parser.add_argument(
        "--no-image-optimize",
        action="store_true",
        help="Send original image bytes to the model instead of optimized JPEGs.",
    )
    parser.add_argument(
        "--pdf-text-limit",
        type=int,
        default=1800,
        help="Maximum extracted PDF text characters sent to the model. Use 0 for no limit.",
    )
    parser.add_argument(
        "--min-pdf-text-chars",
        type=int,
        default=60,
        help="Use PDF text extraction when at least this many characters are found.",
    )
    parser.add_argument(
        "--force-pdf-images",
        action="store_true",
        help="Render PDFs as images instead of using embedded text.",
    )
    parser.add_argument(
        "--no-copy",
        action="store_true",
        help="Do not copy receipts into organized category folders.",
    )
    parser.add_argument(
        "--reprocess",
        action="store_true",
        help="Ignore the processed-file index and ask the model to read every file again.",
    )
    parser.add_argument(
        "--reset-index",
        action="store_true",
        help="Start with an empty processed-file index for this run.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List detected receipt files and cache status without calling the model.",
    )
    return parser


def emit_event(on_event: Any, event_type: str, **payload: Any) -> None:
    if on_event:
        on_event({"type": event_type, **payload})


def recognize_and_parse(
    client: OllamaClient,
    prepared: PreparedReceipt,
    source_name: str,
    args: argparse.Namespace,
    on_event: Any,
    event_base: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    raw_response = client.recognize(prepared.prompt, prepared.images)
    emit_event(on_event, "model_response", **event_base, raw_response=raw_response)

    try:
        parsed = parse_and_validate_model_json(raw_response)
        if prepared.extracted_text:
            parsed = merge_pdf_text_fallback(parsed, prepared.extracted_text)
        return parsed, raw_response
    except ValueError as first_error:
        last_error: Exception = first_error

    if prepared.extracted_text:
        emit_event(on_event, "text_fallback", **event_base)
        return deterministic_receipt_from_text(prepared.extracted_text), raw_response

    if raw_response.strip() and not args.no_json_repair:
        emit_event(on_event, "json_repair", **event_base)
        repair_response = client.recognize(build_json_repair_prompt(raw_response), [])
        emit_event(on_event, "model_response", **event_base, raw_response=repair_response)
        try:
            parsed = parse_and_validate_model_json(repair_response)
            return parsed, repair_response
        except ValueError as exc:
            last_error = exc

    for attempt in range(max(0, args.model_retries)):
        emit_event(on_event, "model_retry", **event_base, attempt=attempt + 1)
        retry_response = client.recognize(
            build_retry_prompt(source_name, prepared.extracted_text),
            prepared.images,
        )
        emit_event(on_event, "model_response", **event_base, raw_response=retry_response)
        try:
            parsed = parse_and_validate_model_json(retry_response)
            return parsed, retry_response
        except ValueError as exc:
            last_error = exc

    raise last_error


def merge_pdf_text_fallback(parsed: dict[str, Any], extracted_text: str) -> dict[str, Any]:
    fallback = deterministic_receipt_from_text(extracted_text)
    merged = copy.deepcopy(parsed)

    for field in ("merchant", "date", "currency", "tax_amount", "payment_method"):
        if fallback.get(field) is not None:
            merged[field] = fallback[field]

    if fallback.get("total_amount") is not None:
        merged["total_amount"] = fallback["total_amount"]

    fallback_category = fallback.get("category")
    fallback_subcategory = fallback.get("subcategory")
    if (
        fallback_category
        and fallback_category != "andet"
        and is_allowed_category_pair(fallback_category, fallback_subcategory)
    ):
        merged["category"] = fallback_category
        merged["subcategory"] = fallback_subcategory

    if fallback.get("items"):
        parsed_items = parsed.get("items")
        if not isinstance(parsed_items, list) or not parsed_items:
            merged["items"] = fallback["items"]
        elif amounts_disagree(parsed.get("total_amount"), fallback.get("total_amount")):
            merged["items"] = fallback["items"]

    merged["notes"] = combine_notes(parsed.get("notes"), fallback.get("notes"))
    merged["confidence"] = max(
        confidence_or_none(parsed.get("confidence")) or 0.0,
        confidence_or_none(fallback.get("confidence")) or 0.0,
    )
    return merged


def amounts_disagree(left: Any, right: Any) -> bool:
    left_number = number_or_none(left)
    right_number = number_or_none(right)
    if left_number is None or right_number is None:
        return False
    return abs(left_number - right_number) > max(1.0, right_number * 0.02)


def combine_notes(left: Any, right: Any) -> str | None:
    parts = [clean_string(left), clean_string(right)]
    clean_parts = [part for part in parts if part]
    if not clean_parts:
        return None
    return " | ".join(dict.fromkeys(clean_parts))[:500]


def process_receipts(
    args: argparse.Namespace,
    on_event: Any = None,
    should_stop: Any = None,
) -> tuple[int, list[dict[str, Any]]]:
    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    organized_dir = Path(args.organized_dir)
    project = clean_string(args.project)
    index_path = Path(args.index_file) if args.index_file else output_dir / "receipt_index.json"
    index_data = load_index(index_path)
    if args.reset_index:
        index_data = {"version": INDEX_VERSION, "files": {}}
    indexed_files: dict[str, Any] = index_data["files"]

    if not input_dir.exists():
        emit_event(on_event, "fatal", message=f"Input directory does not exist: {input_dir}")
        return 2, []

    only_files = list(args.only_file or [])
    if args.rerun_file:
        only_files.extend(args.rerun_file)
        args.reprocess = True

    files = filter_receipt_files(iter_receipt_files(input_dir), input_dir, only_files)
    if args.limit is not None:
        files = files[: args.limit]

    if not files:
        emit_event(on_event, "no_files", input_dir=str(input_dir))
        return 0, []

    emit_event(
        on_event,
        "scan",
        input_dir=str(input_dir),
        file_count=len(files),
        index_count=len(indexed_files),
        index_path=str(index_path),
    )
    if args.dry_run:
        for path in files:
            fingerprint = file_fingerprint(path)
            cached = indexed_files.get(fingerprint["source_sha256"])
            status = cache_status(cached)
            emit_event(on_event, "dry_run_file", status=status, path=str(path))
        return 0, []

    client = OllamaClient(
        args.ollama_host,
        args.model,
        args.timeout,
        args.num_ctx,
        args.num_predict,
    )
    results: list[dict[str, Any]] = []

    for index, path in enumerate(files, start=1):
        if should_stop and should_stop():
            emit_event(on_event, "stopped", processed=len(results), total=len(files))
            break

        fingerprint = file_fingerprint(path)
        cached = indexed_files.get(fingerprint["source_sha256"])

        if can_reuse_cached_receipt(cached, args.reprocess):
            receipt = cached_receipt_for_run(cached, path, fingerprint, project)
            if not args.no_copy:
                organized_path = organize_copy(path, receipt, organized_dir, project)
                receipt["organized_path"] = str(organized_path)
            else:
                receipt["organized_path"] = None
            results.append(receipt)
            write_outputs(results, output_dir)
            emit_event(
                on_event,
                "skipped",
                index=index,
                total=len(files),
                path=str(path),
                receipt=receipt,
            )
            continue

        if cached and cached.get("status") == "ok" and cached.get("category_profile") != CATEGORY_PROFILE:
            emit_event(
                on_event,
                "reprocessing_stale",
                index=index,
                total=len(files),
                path=str(path),
            )
        elif cached and cached.get("status") == "error":
            emit_event(
                on_event,
                "retrying",
                index=index,
                total=len(files),
                path=str(path),
            )
        else:
            emit_event(
                on_event,
                "processing",
                index=index,
                total=len(files),
                path=str(path),
            )

        prepared: PreparedReceipt | None = None
        raw_response: str | None = None
        try:
            prepared = prepare_receipt(path, args)
            emit_event(
                on_event,
                "prepared",
                index=index,
                total=len(files),
                path=str(path),
                prompt=prepared.prompt,
                input_mode=prepared.input_mode,
                image_count=len(prepared.images),
                image_bytes=prepared.image_bytes,
                text_chars=prepared.text_chars,
            )
            parsed, raw_response = recognize_and_parse(
                client,
                prepared,
                path.name,
                args,
                on_event,
                {"index": index, "total": len(files), "path": str(path)},
            )
            receipt = normalize_receipt(path, prepared, parsed, raw_response, fingerprint)
            receipt["project"] = project

            if not args.no_copy:
                organized_path = organize_copy(path, receipt, organized_dir, project)
                receipt["organized_path"] = str(organized_path)

            emit_event(
                on_event,
                "result",
                index=index,
                total=len(files),
                path=str(path),
                receipt=receipt,
            )
        except Exception as exc:
            receipt = normalize_receipt(
                path,
                prepared,
                None,
                raw_response,
                fingerprint,
                str(exc),
            )
            receipt["project"] = project
            emit_event(
                on_event,
                "error",
                index=index,
                total=len(files),
                path=str(path),
                receipt=receipt,
                message=str(exc),
            )

        results.append(receipt)
        indexed_files[fingerprint["source_sha256"]] = copy.deepcopy(receipt)
        save_index(index_path, index_data)
        json_path, csv_path = write_outputs(results, output_dir)
        emit_event(
            on_event,
            "outputs_updated",
            json_path=str(json_path),
            csv_path=str(csv_path),
            index_path=str(index_path),
        )

    json_path, csv_path = write_outputs(results, output_dir)
    save_index(index_path, index_data)

    skipped = sum(1 for receipt in results if receipt.get("skipped"))
    errors = sum(1 for receipt in results if receipt["status"] == "error")
    processed = len(results) - skipped
    emit_event(
        on_event,
        "done",
        json_path=str(json_path),
        csv_path=str(csv_path),
        index_path=str(index_path),
        organized_dir=str(organized_dir),
        no_copy=args.no_copy,
        processed=processed,
        skipped=skipped,
        errors=errors,
    )
    return (1 if errors else 0), results


def cli_event_printer(event: dict[str, Any]) -> None:
    event_type = event["type"]
    if event_type == "fatal":
        print(event["message"], file=sys.stderr)
    elif event_type == "no_files":
        print(f"No supported receipt files found in {event['input_dir']}.")
    elif event_type == "scan":
        print(f"Found {event['file_count']} receipt file(s) in {event['input_dir']}.")
        print(f"Loaded {event['index_count']} indexed file(s) from {event['index_path']}.")
    elif event_type == "dry_run_file":
        print(f"{event['status']}\t{event['path']}")
    elif event_type == "processing":
        print(f"[{event['index']}/{event['total']}] Processing {event['path']}")
    elif event_type == "retrying":
        print(f"[{event['index']}/{event['total']}] Retrying previous error for {event['path']}")
    elif event_type == "reprocessing_stale":
        print(
            f"[{event['index']}/{event['total']}] Reprocessing {event['path']} "
            "because the category profile changed"
        )
    elif event_type == "prepared":
        if event["image_count"]:
            print(
                "  -> "
                f"{event['input_mode']}, {event['image_count']} image(s), "
                f"{event['image_bytes'] / 1024:.0f} KB sent to model"
            )
    elif event_type == "json_repair":
        print("  -> repairing malformed JSON")
    elif event_type == "model_retry":
        print(f"  -> retrying model output ({event['attempt']})")
    elif event_type == "text_fallback":
        print("  -> using deterministic PDF text fallback")
    elif event_type == "skipped":
        receipt = event["receipt"]
        print(
            f"[{event['index']}/{event['total']}] Skipping {event['path']} "
            f"(already understood as {receipt['category']} / {receipt['subcategory']})"
        )
    elif event_type == "result":
        receipt = event["receipt"]
        print(
            "  -> "
            f"{receipt['category']} / {receipt['subcategory']} | "
            f"{receipt.get('merchant') or 'unknown merchant'} | "
            f"{receipt.get('total_amount') or 'unknown total'}"
        )
    elif event_type == "error":
        print(f"  !! {event['message']}", file=sys.stderr)
    elif event_type == "stopped":
        print(f"Stopped after {event['processed']} file(s).")
    elif event_type == "done":
        print(f"Wrote {event['json_path']}")
        print(f"Wrote {event['csv_path']}")
        print(f"Updated {event['index_path']}")
        if not event["no_copy"]:
            print(f"Organized copies are in {event['organized_dir']}")
        print(
            "Summary: "
            f"{event['processed']} processed, "
            f"{event['skipped']} skipped, "
            f"{event['errors']} error(s)."
        )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    code, _results = process_receipts(args, cli_event_printer)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
