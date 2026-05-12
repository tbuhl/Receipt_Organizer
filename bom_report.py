from __future__ import annotations

import argparse
import csv
import html
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


def money(value: Any) -> float:
    if isinstance(value, bool) or value is None:
        return 0.0
    if isinstance(value, int | float):
        return float(value)
    try:
        return float(str(value).replace(".", "").replace(",", "."))
    except ValueError:
        return 0.0


def text(value: Any, fallback: str = "") -> str:
    if value is None:
        return fallback
    value_text = str(value).strip()
    return value_text or fallback


def load_receipts_from_index(index_path: Path, project: str | None) -> list[dict[str, Any]]:
    if not index_path.exists():
        raise FileNotFoundError(f"Could not find index file: {index_path}")

    data = json.loads(index_path.read_text(encoding="utf-8"))
    files = data.get("files", {})
    if not isinstance(files, dict):
        return []

    receipts: list[dict[str, Any]] = []
    for receipt in files.values():
        if not isinstance(receipt, dict) or receipt.get("status") != "ok":
            continue
        if project and receipt.get("project") != project:
            continue
        receipts.append(receipt)
    return sorted(receipts, key=lambda item: text(item.get("source_name")).lower())


def receipt_rows(receipts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for receipt in receipts:
        items = receipt.get("items")
        if not isinstance(items, list) or not items:
            rows.append(item_row(receipt, None))
            continue
        for item in items:
            if isinstance(item, dict):
                rows.append(item_row(receipt, item))
    return rows


def item_row(receipt: dict[str, Any], item: dict[str, Any] | None) -> dict[str, Any]:
    item = item or {}
    return {
        "category": text(item.get("category") or receipt.get("category"), "andet"),
        "subcategory": text(item.get("subcategory") or receipt.get("subcategory"), "ukategoriseret"),
        "item": text(item.get("name"), "Unitemized receipt"),
        "quantity": item.get("quantity"),
        "unit_price": item.get("unit_price"),
        "line_total": item.get("total_price"),
        "receipt_total": receipt.get("total_amount"),
        "currency": text(receipt.get("currency"), "DKK"),
        "merchant": text(receipt.get("merchant"), "Unknown"),
        "date": text(receipt.get("date")),
        "source": text(receipt.get("source_name")),
        "confidence": receipt.get("confidence"),
    }


def build_bom_report(
    index_path: Path,
    html_path: Path,
    csv_path: Path,
    project: str | None = None,
) -> dict[str, Any]:
    receipts = load_receipts_from_index(index_path, project)
    rows = receipt_rows(receipts)

    receipt_total = sum(money(receipt.get("total_amount")) for receipt in receipts)
    category_totals: dict[tuple[str, str], float] = defaultdict(float)
    for receipt in receipts:
        key = (
            text(receipt.get("category"), "andet"),
            text(receipt.get("subcategory"), "ukategoriseret"),
        )
        category_totals[key] += money(receipt.get("total_amount"))

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        fieldnames = [
            "category",
            "subcategory",
            "item",
            "quantity",
            "unit_price",
            "line_total",
            "receipt_total",
            "currency",
            "merchant",
            "date",
            "source",
            "confidence",
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(
        render_html(receipts, rows, category_totals, receipt_total, project),
        encoding="utf-8",
    )

    return {
        "receipt_count": len(receipts),
        "item_count": len(rows),
        "total_amount": receipt_total,
        "html_path": str(html_path),
        "csv_path": str(csv_path),
    }


def render_html(
    receipts: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    category_totals: dict[tuple[str, str], float],
    receipt_total: float,
    project: str | None,
) -> str:
    title = f"{project or 'Project'} Bill of Materials"
    generated_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    sorted_categories = sorted(category_totals.items(), key=lambda item: item[1], reverse=True)
    top_category = sorted_categories[0][0][0] if sorted_categories else "n/a"

    category_rows = "\n".join(
        f"""
        <tr>
          <td>{escape(category)}</td>
          <td>{escape(subcategory)}</td>
          <td class="num">{amount(total)}</td>
        </tr>
        """
        for (category, subcategory), total in sorted_categories
    )

    item_rows = "\n".join(
        f"""
        <tr>
          <td>{escape(row['category'])}</td>
          <td>{escape(row['subcategory'])}</td>
          <td>{escape(row['item'])}</td>
          <td class="num">{plain_number(row['quantity'])}</td>
          <td class="num">{amount(row['unit_price']) if row['unit_price'] is not None else ''}</td>
          <td class="num">{amount(row['line_total']) if row['line_total'] is not None else ''}</td>
          <td class="num">{amount(row['receipt_total']) if row['receipt_total'] is not None else ''}</td>
          <td>{escape(row['merchant'])}</td>
          <td>{escape(row['date'])}</td>
          <td>{escape(row['source'])}</td>
        </tr>
        """
        for row in rows
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <style>
    :root {{
      color-scheme: light;
      --ink: #1f2933;
      --muted: #5f6c7b;
      --line: #d8dee8;
      --paper: #f7f8fb;
      --panel: #ffffff;
      --accent: #176b5b;
      --accent-soft: #e5f3ef;
    }}
    body {{
      margin: 0;
      font: 14px/1.45 "Segoe UI", Arial, sans-serif;
      color: var(--ink);
      background: var(--paper);
    }}
    header {{
      padding: 28px 36px 18px;
      background: var(--panel);
      border-bottom: 1px solid var(--line);
    }}
    h1 {{
      margin: 0 0 6px;
      font-size: 28px;
      letter-spacing: 0;
    }}
    .meta {{
      color: var(--muted);
    }}
    main {{
      padding: 24px 36px 40px;
    }}
    .cards {{
      display: grid;
      grid-template-columns: repeat(4, minmax(160px, 1fr));
      gap: 14px;
      margin-bottom: 22px;
    }}
    .card {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
    }}
    .label {{
      color: var(--muted);
      font-size: 12px;
      text-transform: uppercase;
    }}
    .value {{
      margin-top: 6px;
      font-size: 24px;
      font-weight: 650;
    }}
    section {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      margin-top: 18px;
      overflow: hidden;
    }}
    h2 {{
      margin: 0;
      padding: 14px 16px;
      font-size: 16px;
      background: var(--accent-soft);
      color: var(--accent);
      border-bottom: 1px solid var(--line);
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
    }}
    th, td {{
      padding: 9px 10px;
      border-bottom: 1px solid var(--line);
      text-align: left;
      vertical-align: top;
    }}
    th {{
      font-size: 12px;
      color: var(--muted);
      background: #fbfcfe;
      position: sticky;
      top: 0;
    }}
    .num {{
      text-align: right;
      white-space: nowrap;
    }}
    .scroll {{
      max-height: 620px;
      overflow: auto;
    }}
    @media (max-width: 900px) {{
      .cards {{
        grid-template-columns: repeat(2, minmax(160px, 1fr));
      }}
      main, header {{
        padding-left: 18px;
        padding-right: 18px;
      }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>{escape(title)}</h1>
    <div class="meta">Generated {escape(generated_at)} from the local receipt index.</div>
  </header>
  <main>
    <div class="cards">
      <div class="card"><div class="label">Receipts</div><div class="value">{len(receipts)}</div></div>
      <div class="card"><div class="label">BOM lines</div><div class="value">{len(rows)}</div></div>
      <div class="card"><div class="label">Total</div><div class="value">{amount(receipt_total)}</div></div>
      <div class="card"><div class="label">Largest category</div><div class="value">{escape(top_category)}</div></div>
    </div>

    <section>
      <h2>Category Summary</h2>
      <table>
        <thead><tr><th>Category</th><th>Subcategory</th><th class="num">Receipt Total</th></tr></thead>
        <tbody>{category_rows}</tbody>
      </table>
    </section>

    <section>
      <h2>Material Lines</h2>
      <div class="scroll">
        <table>
          <thead>
            <tr>
              <th>Category</th><th>Subcategory</th><th>Item</th><th class="num">Qty</th>
              <th class="num">Unit</th><th class="num">Line</th><th class="num">Receipt</th>
              <th>Merchant</th><th>Date</th><th>Source</th>
            </tr>
          </thead>
          <tbody>{item_rows}</tbody>
        </table>
      </div>
    </section>
  </main>
</body>
</html>
"""


def escape(value: Any) -> str:
    return html.escape(text(value))


def amount(value: Any) -> str:
    return f"{money(value):,.2f}"


def plain_number(value: Any) -> str:
    if value is None:
        return ""
    number = money(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:g}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an HTML/CSV bill of materials from the receipt index.")
    parser.add_argument("--index-file", default="output/receipt_index.json")
    parser.add_argument("--html", default="output/bom.html")
    parser.add_argument("--csv", default="output/bom.csv")
    parser.add_argument("--project", default=None)
    args = parser.parse_args()

    summary = build_bom_report(
        index_path=Path(args.index_file),
        html_path=Path(args.html),
        csv_path=Path(args.csv),
        project=args.project,
    )
    print(f"Wrote {summary['html_path']}")
    print(f"Wrote {summary['csv_path']}")
    print(
        f"Included {summary['receipt_count']} receipt(s), "
        f"{summary['item_count']} BOM line(s), total {summary['total_amount']:.2f}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
