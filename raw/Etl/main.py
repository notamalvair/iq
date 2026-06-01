import json
import logging
import multiprocessing as mp
import queue
import re
import time
from collections import defaultdict
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from typing import Any


ROOT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT_DIR / "_cleaned"
OUTPUT_PRODUCTS_DIR = OUTPUT_DIR / "products"
OUTPUT_WC_PRODUCTS_DIR = OUTPUT_DIR / "wc_products"
LOG_PATH = OUTPUT_DIR / "etl.log"
MAPPING_PATH = ROOT_DIR / "mapping.php"
SKIP_DIR_NAMES = {"Etl", "_transformed", "_cleaned"}
FILE_TIMEOUT_SECONDS = 5
INTER_FILE_DELAY_SECONDS = 5

DESCRIPTION_PREFIX = "PROP_20__"
SPECS_PREFIX = "PROP_21__"
SIMPLE_MAPPING_RE = re.compile(r"'([^']+)'\s*=>\s*'([^']+)'")
COMPLEX_MAPPING_RE = re.compile(r"'([^']+)'\s*=>\s*\[(.*?)\]")
PAIR_RE = re.compile(r"'([^']+)'\s*=>\s*'([^']*)'")

PRICE_RE = re.compile(r"^PROP\[78\]\[(?P<row>[^\]]+)\]\[VALUE\]\[(?P<field>price|city|old_price)\]$")
RELATION_KEY_RE = re.compile(r"^PROP\[(?P<prop>29|30|31|32)\]\[(?P<row>[^\]]+)\]$")
WHITESPACE_RE = re.compile(r"[ \t\u00a0\u2007\u202f]+")
MULTILINE_RE = re.compile(r"\n{3,}")
INNER_TAG_RE = re.compile(r"</?(?:tbody|thead|tfoot|span|strong|b|i|u)[^>]*>", re.IGNORECASE)
MOJIBAKE_RE = re.compile(r"(?:Ð|Ñ|вЂ|В«|В»|Ж’|Р[А-Яа-яЁё]|С[А-Яа-яЁё])")


class HtmlToTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lowered = tag.lower()
        if lowered in {"br", "p", "div", "li", "ul", "ol", "table", "tr", "section", "article"}:
            self.parts.append("\n")
        elif lowered in {"td", "th"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered in {"p", "div", "li", "ul", "ol", "table", "tr", "td", "th", "section", "article"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def get_text(self) -> str:
        return "".join(self.parts)


def setup_logging() -> logging.Logger:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("etl_cleaner")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")

    file_handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(logging.INFO)
    stream_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    return logger


@lru_cache(maxsize=1)
def load_wc_mapping() -> dict[str, Any]:
    if not MAPPING_PATH.exists():
        return {}

    content = MAPPING_PATH.read_text(encoding="utf-8")
    mapping: dict[str, Any] = {}

    for line in content.splitlines():
        stripped = line.strip()
        if "=>" not in stripped or stripped.startswith("//"):
            continue

        complex_match = COMPLEX_MAPPING_RE.search(stripped)
        if complex_match:
            source_key = complex_match.group(1)
            inner = complex_match.group(2)
            parsed_inner = {key: value for key, value in PAIR_RE.findall(inner)}
            if parsed_inner:
                mapping[source_key] = parsed_inner
            continue

        simple_match = SIMPLE_MAPPING_RE.search(stripped)
        if simple_match:
            mapping[simple_match.group(1)] = simple_match.group(2)

    return mapping


def iter_product_dirs(root_dir: Path) -> list[Path]:
    product_dirs: list[Path] = []
    for entry in sorted(root_dir.iterdir(), key=lambda path: path.name):
        if not entry.is_dir() or entry.name in SKIP_DIR_NAMES:
            continue
        product_json_path = entry / "etl" / "product.json"
        if product_json_path.exists():
            product_dirs.append(entry)
    return product_dirs


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def json_dump(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def normalize_text(value: str) -> str:
    normalized = (value or "").replace("\r", "\n")
    normalized = normalized.replace("\u00a0", " ").replace("\u200b", "")
    normalized = normalized.replace("\u2011", "-").replace("\u2013", "-").replace("\u2014", "-")
    normalized = normalized.replace("« ", "«").replace(" »", "»")
    normalized = WHITESPACE_RE.sub(" ", normalized)
    lines = [line.strip() for line in normalized.split("\n")]
    normalized = "\n".join(line for line in lines if line)
    normalized = re.sub(r" ?([,.;:!?])", r"\1", normalized)
    normalized = MULTILINE_RE.sub("\n\n", normalized)
    return normalized.strip()


def strip_html(raw_html: str) -> str:
    parser = HtmlToTextParser()
    parser.feed(INNER_TAG_RE.sub("", raw_html or ""))
    parser.close()
    return normalize_text(parser.get_text())


def dedupe_adjacent_strings(items: list[str]) -> tuple[list[str], int]:
    cleaned: list[str] = []
    removed = 0
    for item in items:
        if cleaned and item == cleaned[-1]:
            removed += 1
            continue
        cleaned.append(item)
    return cleaned, removed


def dedupe_adjacent_lines(text: str) -> tuple[str, int]:
    lines = [line for line in normalize_text(text).split("\n") if line]
    deduped_lines, removed = dedupe_adjacent_strings(lines)
    return "\n".join(deduped_lines), removed


def mojibake_score(value: str) -> tuple[int, int]:
    text = value or ""
    score = len(MOJIBAKE_RE.findall(text))
    return score, -len(text.strip())


def choose_best_candidate(candidates: list[str]) -> str:
    non_empty = [candidate for candidate in candidates if candidate and candidate.strip()]
    if not non_empty:
        return ""
    return min(non_empty, key=mojibake_score)


def collect_field_candidates(data: dict[str, Any], prefix: str) -> tuple[str, str]:
    fields = data.get("fields", {})
    html_fields = data.get("html_fields", {})
    html_candidates: list[str] = []
    text_candidates: list[str] = []

    for key, value in fields.items():
        if not key.startswith(prefix) or not key.endswith("__VALUE__TEXT_"):
            continue
        if isinstance(value, str):
            html_candidates.append(value)

    for key, value in html_fields.items():
        if not key.startswith(prefix) or not key.endswith("__VALUE__TEXT_") or not isinstance(value, dict):
            continue
        raw_html = value.get("raw_html")
        clean_text = value.get("clean_text")
        if isinstance(raw_html, str):
            html_candidates.append(raw_html)
        if isinstance(clean_text, str):
            text_candidates.append(clean_text)

    return choose_best_candidate(html_candidates), choose_best_candidate(text_candidates)


def clean_description(data: dict[str, Any]) -> tuple[str, dict[str, int]]:
    raw_html, raw_text = collect_field_candidates(data, DESCRIPTION_PREFIX)
    source_text = strip_html(raw_html) if raw_html else normalize_text(raw_text)
    cleaned_text, duplicates_removed = dedupe_adjacent_lines(source_text)
    stats = {
        "description_duplicates_removed": duplicates_removed,
        "description_source_had_html": int(bool(raw_html)),
    }
    return cleaned_text, stats


def parse_specs_html(raw_html: str) -> tuple[list[dict[str, str]], int]:
    current_section = ""
    rows: list[dict[str, str]] = []
    seen_rows: set[tuple[str, str, str]] = set()
    duplicates_removed = 0

    for row_match in re.finditer(r"<tr\b[^>]*>(.*?)</tr>", raw_html or "", flags=re.IGNORECASE | re.DOTALL):
        row_html = row_match.group(1)
        cells = [
            normalize_text(strip_html(cell_match.group(1)))
            for cell_match in re.finditer(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", row_html, flags=re.IGNORECASE | re.DOTALL)
        ]
        cells = [cell for cell in cells if cell]
        if not cells:
            continue

        if len(cells) >= 3:
            if cells[0]:
                current_section = cells[0]
            name = cells[1]
            value = cells[2]
        elif len(cells) == 2:
            name, value = cells
        else:
            current_section = cells[0]
            continue

        row_key = (current_section, name, value)
        if row_key in seen_rows:
            duplicates_removed += 1
            continue
        seen_rows.add(row_key)
        rows.append({"section": current_section, "name": name, "value": value})

    return rows, duplicates_removed


def specs_to_text(specs: list[dict[str, str]]) -> str:
    lines: list[str] = []
    current_section = ""
    for spec in specs:
        section = spec.get("section", "")
        name = spec.get("name", "")
        value = spec.get("value", "")
        if section and section != current_section:
            lines.append(section)
            current_section = section
        if not name and value:
            lines.append(value)
        elif name == section:
            lines.append(f"{name}: {value}")
        else:
            lines.append(f"{name}: {value}")
    cleaned_lines, _ = dedupe_adjacent_strings(lines)
    return "\n".join(cleaned_lines)


def clean_specs(data: dict[str, Any]) -> tuple[list[dict[str, str]], str, dict[str, int]]:
    raw_html, raw_text = collect_field_candidates(data, SPECS_PREFIX)
    if raw_html:
        specs, duplicates_removed = parse_specs_html(raw_html)
        specs_text = specs_to_text(specs)
    else:
        fallback_text, duplicates_removed = dedupe_adjacent_lines(raw_text)
        specs = []
        specs_text = fallback_text

    stats = {
        "spec_duplicates_removed": duplicates_removed,
        "spec_rows": len(specs),
        "spec_source_had_html": int(bool(raw_html)),
    }
    return specs, specs_text, stats


def parse_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, list) and value:
        for item in reversed(value):
            if isinstance(item, bool):
                return item
            if isinstance(item, str):
                if item.upper() == "Y":
                    return True
                if item.upper() == "N":
                    return False
    if isinstance(value, str):
        if value.upper() == "Y":
            return True
        if value.upper() == "N":
            return False
    return None


def parse_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        cleaned = value.strip().replace(" ", "")
        if cleaned.isdigit():
            return int(cleaned)
    return None


def normalize_number(value: str) -> int | None:
    cleaned = (value or "").strip().replace(" ", "").replace(",", "")
    if not cleaned or not cleaned.isdigit():
        return None
    return int(cleaned)


def dedupe_list(items: list[Any]) -> list[Any]:
    unique_items: list[Any] = []
    seen: set[str] = set()
    for item in items:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True) if isinstance(item, (dict, list)) else str(item)
        if key in seen:
            continue
        seen.add(key)
        unique_items.append(item)
    return unique_items


def extract_prices(fields: dict[str, Any]) -> list[dict[str, int | str | None]]:
    grouped: dict[str, dict[str, Any]] = defaultdict(dict)
    for key, value in fields.items():
        match = PRICE_RE.match(key)
        if not match:
            continue
        row_key = match.group("row")
        if row_key.startswith("n"):
            continue
        grouped[row_key][match.group("field")] = value

    prices: list[dict[str, int | str | None]] = []
    for row_key in sorted(grouped):
        row = grouped[row_key]
        price = normalize_number(str(row.get("price", "")))
        old_price = normalize_number(str(row.get("old_price", "")))
        city = str(row.get("city", "")).strip() or None
        if price is None and old_price is None and city is None:
            continue
        prices.append(
            {
                "city_id": city,
                "price": price,
                "old_price": old_price,
            }
        )
    return dedupe_list(prices)


def extract_relations(fields: dict[str, Any], product_id: int | None) -> dict[str, Any]:
    relations: dict[str, Any] = {
        "property_29_id": None,
        "property_31_id": None,
        "property_30_ids": [],
        "property_32_ids": [],
    }

    for key, value in fields.items():
        match = RELATION_KEY_RE.match(key)
        if not match:
            continue
        prop = match.group("prop")
        row_key = match.group("row")
        if row_key.startswith("n"):
            continue
        parsed_value = parse_int(value)
        if parsed_value is None:
            continue
        if prop in {"29", "31"}:
            relations[f"property_{prop}_id"] = parsed_value
        else:
            if product_id is not None and parsed_value == product_id:
                continue
            relations[f"property_{prop}_ids"].append(parsed_value)

    relations["property_30_ids"] = dedupe_list(relations["property_30_ids"])
    relations["property_32_ids"] = dedupe_list(relations["property_32_ids"])
    return relations


def extract_photos(data: dict[str, Any]) -> list[str]:
    photos = data.get("photos", [])
    local_paths = [str(photo.get("local_path", "")).strip() for photo in photos if isinstance(photo, dict)]
    return [path for path in dedupe_list(local_paths) if path]


def build_short_description(description: str) -> str:
    normalized = normalize_text(description)
    if not normalized:
        return ""
    first_block = normalized.split("\n", 1)[0].strip()
    return first_block or normalized[:220].strip()


def select_primary_price(prices: list[dict[str, int | str | None]]) -> dict[str, int | str | None] | None:
    priced = [price for price in prices if isinstance(price.get("price"), int)]
    if not priced:
        return None

    for price in priced:
        if price.get("city_id") is None:
            return price

    return min(priced, key=lambda item: int(item["price"]))


def extract_spec_value(specifications: list[dict[str, str]], names: tuple[str, ...]) -> str | None:
    normalized_names = {name.casefold() for name in names}
    for spec in specifications:
        spec_name = str(spec.get("name", "")).strip().casefold()
        if spec_name in normalized_names:
            value = normalize_text(str(spec.get("value", "")))
            return value or None
    return None


def build_wc_attributes(specifications: list[dict[str, str]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[str]] = {}
    for spec in specifications:
        name = normalize_text(str(spec.get("name", "")))
        value = normalize_text(str(spec.get("value", "")))
        if not name or not value:
            continue
        grouped.setdefault(name, [])
        if value not in grouped[name]:
            grouped[name].append(value)

    attributes: list[dict[str, Any]] = []
    for position, name in enumerate(grouped, start=1):
        attributes.append(
            {
                "name": name,
                "options": grouped[name],
                "visible": True,
                "variation": False,
                "position": position,
            }
        )
    return attributes


def build_wc_meta(clean_product: dict[str, Any]) -> list[dict[str, Any]]:
    relations = clean_product.get("relations", {})
    source = clean_product.get("source", {})
    meta = [
        {"key": "source_product_id", "value": clean_product.get("product_id")},
        {"key": "product_key", "value": clean_product.get("product_key")},
        {"key": "source_product_json_path", "value": source.get("product_json_path")},
        {"key": "source_page_html_path", "value": source.get("page_html_path")},
        {"key": "property_29_id", "value": relations.get("property_29_id")},
        {"key": "property_31_id", "value": relations.get("property_31_id")},
        {"key": "property_30_ids", "value": relations.get("property_30_ids", [])},
        {"key": "property_32_ids", "value": relations.get("property_32_ids", [])},
    ]
    return [item for item in meta if item["value"] not in (None, "", [])]


def has_any_keyword(text: str, keywords: tuple[str, ...]) -> bool:
    return any(keyword in text for keyword in keywords)


def infer_category_path(name: str, description: str, specs_text: str) -> list[str]:
    combined = " ".join([name, description, specs_text]).lower()

    if has_any_keyword(combined, ("iphone", "galaxy s", "galaxy a", "flip", "fold", "oneplus", "pixel", "nothing phone", "huawei pura", "смартфон")):
        if "iphone" in combined:
            return ["Электроника", "Смартфоны", "Apple", "iPhone"]
        if has_any_keyword(combined, ("galaxy", " samsung ", "samsung")):
            return ["Электроника", "Смартфоны", "Samsung", "Galaxy"]
        if "oneplus" in combined:
            return ["Электроника", "Смартфоны", "OnePlus"]
        if "pixel" in combined:
            return ["Электроника", "Смартфоны", "Google Pixel"]
        if "nothing phone" in combined:
            return ["Электроника", "Смартфоны", "Nothing"]
        if "huawei pura" in combined:
            return ["Электроника", "Смартфоны", "Huawei"]
        if "xiaomi note" in combined:
            return ["Электроника", "Смартфоны", "Xiaomi"]
        return ["Электроника", "Смартфоны"]

    if has_any_keyword(combined, ("macbook",)):
        return ["Электроника", "Ноутбуки", "Apple", "MacBook"]

    if has_any_keyword(combined, ("ipad", "xiaomi pad")):
        if "ipad" in combined:
            return ["Электроника", "Планшеты", "Apple", "iPad"]
        return ["Электроника", "Планшеты", "Xiaomi"]

    if has_any_keyword(combined, ("airpods", "galaxy buds", "наушники", "wh-1000", "wh-ult", "sony wh-")):
        if "airpods" in combined:
            return ["Электроника", "Наушники", "Apple", "AirPods"]
        if "galaxy buds" in combined:
            return ["Электроника", "Наушники", "Samsung"]
        if has_any_keyword(combined, ("sony", "wh-1000", "wh-ult")):
            return ["Электроника", "Наушники", "Sony"]
        return ["Электроника", "Наушники"]

    if has_any_keyword(combined, ("apple watch", "смарт-часы", "forerunner", "fenix", "vivoactive", "watch ultra", "watch se", "watch series")):
        if "apple watch" in combined or "watch ultra" in combined or "watch se" in combined or "watch series" in combined:
            return ["Электроника", "Смарт-часы", "Apple Watch"]
        if "samsung" in combined or "galaxy watch" in combined:
            return ["Электроника", "Смарт-часы", "Samsung"]
        if has_any_keyword(combined, ("forerunner", "fenix", "vivoactive")):
            return ["Электроника", "Смарт-часы", "Garmin"]
        return ["Электроника", "Смарт-часы"]

    if has_any_keyword(combined, ("playstation 5", "ps5", "xbox series", "nintendo switch")):
        if has_any_keyword(combined, ("playstation", "ps5")):
            return ["Игры", "Игровые консоли", "Sony PlayStation"]
        if "xbox" in combined:
            return ["Игры", "Игровые консоли", "Xbox"]
        return ["Игры", "Игровые консоли", "Nintendo Switch"]

    if has_any_keyword(combined, ("ps portal", "playstation portal")):
        return ["Игры", "Портативные игровые устройства", "Sony"]

    if has_any_keyword(combined, ("dualsense", "геймпад")):
        return ["Игры", "Аксессуары для консолей", "Геймпады"]

    if has_any_keyword(combined, ("insta 360", "insta360", "экшн-камера")):
        return ["Фото и видео", "Экшн-камеры", "Insta360"]

    if has_any_keyword(combined, ("canon g7x", "фотоаппарат")):
        return ["Фото и видео", "Фотоаппараты", "Canon"]

    if has_any_keyword(combined, ("яндекс", "алиса", "станция", "умная колонка")):
        return ["Умный дом", "Умные колонки", "Яндекс"]

    if has_any_keyword(combined, ("airwrap", "стайлер")):
        return ["Красота и уход", "Стайлеры", "Dyson"]

    if has_any_keyword(combined, ("supersonic", "фен ")) or combined.endswith("фен"):
        return ["Красота и уход", "Фены", "Dyson"]

    if has_any_keyword(combined, ("airstrait", "выпрямитель")):
        return ["Красота и уход", "Выпрямители", "Dyson"]

    if has_any_keyword(combined, ("очиститель воздуха", "purifier")):
        return ["Бытовая техника", "Климатическая техника", "Очистители воздуха"]

    if "пылесос" in combined:
        return ["Бытовая техника", "Пылесосы", "Dyson"]

    if has_any_keyword(combined, ("расчёска", "расческа", "зажимов")):
        return ["Красота и уход", "Аксессуары для волос", "Dyson"]

    if "apple pencil" in combined or "pencil" in combined:
        return ["Электроника", "Аксессуары", "Стилусы", "Apple Pencil"]

    if "magic mouse" in combined:
        return ["Электроника", "Компьютерные аксессуары", "Мыши", "Apple"]

    if "airtag" in combined:
        return ["Электроника", "Аксессуары", "Трекеры", "Apple"]

    if "wayfarer" in combined:
        return ["Электроника", "Носимые устройства", "Умные очки"]

    if "labubu" in combined:
        return ["Хобби", "Коллекционные фигурки"]

    return ["Электроника", "Прочее"]


def build_woocommerce_product(clean_product: dict[str, Any], mapping: dict[str, Any]) -> dict[str, Any]:
    prices = clean_product.get("prices", [])
    primary_price = select_primary_price(prices)
    current_price = primary_price.get("price") if primary_price else None
    old_price = primary_price.get("old_price") if primary_price else None

    if isinstance(old_price, int) and isinstance(current_price, int) and old_price > current_price:
        regular_price = str(old_price)
        sale_price = str(current_price)
    elif isinstance(current_price, int):
        regular_price = str(current_price)
        sale_price = None
    else:
        regular_price = None
        sale_price = None

    photos = clean_product.get("photos", [])
    image = photos[0] if photos else None
    gallery = photos[1:] if len(photos) > 1 else []
    specifications = clean_product.get("specifications", [])
    categories = clean_product.get("categories", [])

    return {
        "name": clean_product.get("name"),
        "description": clean_product.get("description"),
        "short_description": build_short_description(str(clean_product.get("description", ""))),
        "regular_price": regular_price,
        "sale_price": sale_price,
        "sku": clean_product.get("code") or str(clean_product.get("product_id") or ""),
        "stock_quantity": None,
        "categories": categories,
        "image": image,
        "gallery": gallery,
        "attributes": build_wc_attributes(specifications),
        "meta": build_wc_meta(clean_product),
        "tags": [],
        "status": "publish" if clean_product.get("active") else "draft",
        "weight": extract_spec_value(specifications, ("Вес",)),
        "length": extract_spec_value(specifications, ("Длина, мм", "Длина")),
        "width": extract_spec_value(specifications, ("Ширина, мм", "Ширина")),
        "height": extract_spec_value(specifications, ("Высота, мм", "Высота")),
        "mapping_source": str(MAPPING_PATH.relative_to(ROOT_DIR)) if mapping else None,
    }


def build_clean_product(product_dir: Path) -> tuple[dict[str, Any], dict[str, int]]:
    raw_data = load_json(product_dir / "etl" / "product.json")
    fields = raw_data.get("fields", {})
    source = raw_data.get("source", {})
    mapping = load_wc_mapping()

    product_id = parse_int(source.get("product_id")) or parse_int(fields.get("ID"))
    name = normalize_text(str(fields.get("NAME", "")))
    code = normalize_text(str(fields.get("CODE", "")))
    description, description_stats = clean_description(raw_data)
    specs, specs_text, specs_stats = clean_specs(raw_data)
    category_path = infer_category_path(name, description, specs_text)
    categories = [" > ".join(category_path)] if category_path else []
    clean_product = {
        "product_id": product_id,
        "product_key": product_dir.name,
        "name": name,
        "code": code,
        "active": parse_bool(fields.get("ACTIVE")),
        "sort": parse_int(fields.get("SORT")),
        "description": description,
        "specifications_text": specs_text,
        "specifications": specs,
        "category_path": category_path,
        "categories": categories,
        "prices": extract_prices(fields),
        "relations": extract_relations(fields, product_id),
        "photos": extract_photos(raw_data),
        "source": {
            "product_json_path": str((product_dir / "etl" / "product.json").relative_to(ROOT_DIR)),
            "page_html_path": str((product_dir / "raw" / "page.html").relative_to(ROOT_DIR)),
        },
    }
    clean_product["woocommerce"] = build_woocommerce_product(clean_product, mapping)

    stats = {
        "has_description": int(bool(description)),
        "has_specs": int(bool(specs_text)),
        "has_categories": int(bool(categories)),
        **description_stats,
        **specs_stats,
    }
    return clean_product, stats


def build_clean_product_worker(task_queue: mp.Queue, result_queue: mp.Queue) -> None:
    while True:
        product_dir_str = task_queue.get()
        if product_dir_str is None:
            return
        try:
            clean_product, stats = build_clean_product(Path(product_dir_str))
            result_queue.put(
                {
                    "ok": True,
                    "product_dir": product_dir_str,
                    "clean_product": clean_product,
                    "stats": stats,
                }
            )
        except Exception as exc:
            result_queue.put(
                {
                    "ok": False,
                    "product_dir": product_dir_str,
                    "error": str(exc),
                }
            )


def start_worker() -> tuple[mp.Process, mp.Queue, mp.Queue]:
    task_queue: mp.Queue = mp.Queue()
    result_queue: mp.Queue = mp.Queue()
    process = mp.Process(target=build_clean_product_worker, args=(task_queue, result_queue))
    process.start()
    return process, task_queue, result_queue


def stop_worker(process: mp.Process, task_queue: mp.Queue, result_queue: mp.Queue) -> None:
    if process.is_alive():
        task_queue.put(None)
        process.join(1)
    if process.is_alive():
        process.terminate()
        process.join()
    task_queue.close()
    task_queue.join_thread()
    result_queue.close()
    result_queue.join_thread()


def write_outputs(clean_products: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    OUTPUT_PRODUCTS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_WC_PRODUCTS_DIR.mkdir(parents=True, exist_ok=True)

    for clean_product in clean_products:
        product_key = clean_product["product_key"]
        output_path = OUTPUT_PRODUCTS_DIR / f"{product_key}.json"
        output_path.write_text(json_dump(clean_product), encoding="utf-8")
        wc_output_path = OUTPUT_WC_PRODUCTS_DIR / f"{product_key}.json"
        wc_output_path.write_text(json_dump(clean_product.get("woocommerce", {})), encoding="utf-8")

    products_jsonl_path = OUTPUT_DIR / "products.jsonl"
    with products_jsonl_path.open("w", encoding="utf-8", newline="\n") as fh:
        for clean_product in clean_products:
            fh.write(json.dumps(clean_product, ensure_ascii=False))
            fh.write("\n")

    wc_products_jsonl_path = OUTPUT_DIR / "wc_products.jsonl"
    with wc_products_jsonl_path.open("w", encoding="utf-8", newline="\n") as fh:
        for clean_product in clean_products:
            fh.write(json.dumps(clean_product.get("woocommerce", {}), ensure_ascii=False))
            fh.write("\n")

    summary_path = OUTPUT_DIR / "summary.json"
    summary_path.write_text(json_dump(summary), encoding="utf-8")


def main() -> None:
    logger = setup_logging()
    wc_mapping = load_wc_mapping()
    product_dirs = iter_product_dirs(ROOT_DIR)
    clean_products: list[dict[str, Any]] = []
    aggregate_stats = defaultdict(int)
    errors: list[dict[str, str]] = []
    worker_process, task_queue, result_queue = start_worker()
    logger.info(
        "Batch started | root=%s | files=%s | timeout=%ss | inter_file_delay=%ss | log=%s | mapping=%s | mapping_keys=%s",
        ROOT_DIR,
        len(product_dirs),
        FILE_TIMEOUT_SECONDS,
        INTER_FILE_DELAY_SECONDS,
        LOG_PATH,
        MAPPING_PATH if MAPPING_PATH.exists() else "missing",
        len(wc_mapping),
    )

    try:
        for index, product_dir in enumerate(product_dirs, start=1):
            logger.info("Processing file %s/%s | product_key=%s", index, len(product_dirs), product_dir.name)
            if not worker_process.is_alive():
                logger.warning("Worker was not alive before processing | restarting worker")
                stop_worker(worker_process, task_queue, result_queue)
                worker_process, task_queue, result_queue = start_worker()

            task_queue.put(str(product_dir))

            try:
                result = result_queue.get(timeout=FILE_TIMEOUT_SECONDS)
            except queue.Empty:
                stop_worker(worker_process, task_queue, result_queue)
                logger.error(
                    "Timeout while processing | product_key=%s | timeout=%ss",
                    product_dir.name,
                    FILE_TIMEOUT_SECONDS,
                )
                errors.append(
                    {
                        "product_key": product_dir.name,
                        "error": f"timeout after {FILE_TIMEOUT_SECONDS} seconds",
                    }
                )
                worker_process, task_queue, result_queue = start_worker()
                continue

            if not result.get("ok"):
                error_message = str(result.get("error", "unknown error"))
                logger.error("Failed to process | product_key=%s | error=%s", product_dir.name, error_message)
                errors.append({"product_key": product_dir.name, "error": error_message})
                continue

            clean_product = result["clean_product"]
            stats = result["stats"]
            clean_products.append(clean_product)
            for key, value in stats.items():
                aggregate_stats[key] += value
            logger.info(
                "Processed successfully | product_key=%s | product_id=%s | specs=%s | photos=%s",
                clean_product["product_key"],
                clean_product.get("product_id"),
                len(clean_product.get("specifications", [])),
                len(clean_product.get("photos", [])),
            )

            logger.info("Sleeping between files | seconds=%s", INTER_FILE_DELAY_SECONDS)
            time.sleep(INTER_FILE_DELAY_SECONDS)
    finally:
        stop_worker(worker_process, task_queue, result_queue)
        logger.info("Worker stopped")

    clean_products.sort(key=lambda item: (item.get("product_id") is None, item.get("product_id") or 0, item["product_key"]))

    summary = {
        "root_dir": str(ROOT_DIR),
        "mapping_path": str(MAPPING_PATH),
        "mapping_key_count": len(wc_mapping),
        "product_count_found": len(product_dirs),
        "product_count_cleaned": len(clean_products),
        "error_count": len(errors),
        "errors": errors,
        "stats": dict(sorted(aggregate_stats.items())),
    }

    write_outputs(clean_products, summary)
    logger.info(
        "Outputs written | products_dir=%s | wc_products_dir=%s | products_jsonl=%s | wc_products_jsonl=%s | summary=%s",
        OUTPUT_PRODUCTS_DIR,
        OUTPUT_WC_PRODUCTS_DIR,
        OUTPUT_DIR / "products.jsonl",
        OUTPUT_DIR / "wc_products.jsonl",
        OUTPUT_DIR / "summary.json",
    )
    logger.info(
        "Batch finished | processed=%s/%s | errors=%s",
        len(clean_products),
        len(product_dirs),
        len(errors),
    )

    print(f"Processed products: {len(clean_products)}/{len(product_dirs)}")
    print(f"Output directory: {OUTPUT_DIR}")
    print(f"Errors: {len(errors)}")


if __name__ == "__main__":
    main()
