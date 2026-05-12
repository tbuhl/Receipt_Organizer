from __future__ import annotations

import argparse
import json
import os
import queue
import threading
import webbrowser
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any

from bom_report import build_bom_report
from receipt_organizer import process_receipts


class ReceiptOrganizerApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Summerhouse Receipt Organizer")
        self.geometry("1280x820")
        self.minsize(980, 680)

        self.events: queue.Queue[dict[str, Any]] = queue.Queue()
        self.worker: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.row_details: dict[str, dict[str, Any]] = {}

        cwd = Path.cwd()
        self.input_dir = tk.StringVar(value=str(cwd / "receipts"))
        self.output_dir = tk.StringVar(value=str(cwd / "output"))
        self.organized_dir = tk.StringVar(value=str(cwd / "organized"))
        self.project = tk.StringVar(value="build-project")
        self.model = tk.StringVar(value=os.getenv("RECEIPT_MODEL", "gemma4:latest"))
        self.ollama_host = tk.StringVar(value=os.getenv("OLLAMA_HOST", "http://localhost:11434"))
        self.timeout = tk.StringVar(value="600")
        self.num_ctx = tk.StringVar(value="2048")
        self.num_predict = tk.StringVar(value="1600")
        self.image_max_side = tk.StringVar(value="1200")
        self.image_quality = tk.StringVar(value="78")
        self.pdf_text_limit = tk.StringVar(value="1800")
        self.no_copy = tk.BooleanVar(value=False)
        self.reprocess = tk.BooleanVar(value=False)
        self.reset_index = tk.BooleanVar(value=False)
        self.force_pdf_images = tk.BooleanVar(value=False)
        self.no_image_optimize = tk.BooleanVar(value=False)
        self.selected_only = False

        self._build_ui()
        self.after(100, self._drain_events)

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        top = ttk.Frame(self, padding=(12, 10, 12, 6))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        top.columnconfigure(4, weight=1)

        self._path_row(top, 0, "Input", self.input_dir, self._browse_input)
        self._path_row(top, 1, "Output", self.output_dir, self._browse_output)
        self._path_row(top, 2, "Organized", self.organized_dir, self._browse_organized)

        ttk.Label(top, text="Project").grid(row=0, column=3, sticky="w", padx=(14, 4))
        ttk.Entry(top, textvariable=self.project, width=22).grid(row=0, column=4, sticky="ew")

        ttk.Label(top, text="Model").grid(row=1, column=3, sticky="w", padx=(14, 4))
        ttk.Entry(top, textvariable=self.model, width=22).grid(row=1, column=4, sticky="ew")

        ttk.Label(top, text="Ollama").grid(row=2, column=3, sticky="w", padx=(14, 4))
        ttk.Entry(top, textvariable=self.ollama_host, width=22).grid(row=2, column=4, sticky="ew")

        options = ttk.Frame(self, padding=(12, 0, 12, 8))
        options.grid(row=1, column=0, sticky="ew")
        for column in range(12):
            options.columnconfigure(column, weight=0)
        options.columnconfigure(11, weight=1)

        self._small_entry(options, "Timeout", self.timeout, 0)
        self._small_entry(options, "Context", self.num_ctx, 2)
        self._small_entry(options, "Max output", self.num_predict, 4)
        self._small_entry(options, "Image side", self.image_max_side, 6)
        self._small_entry(options, "Quality", self.image_quality, 8)
        self._small_entry(options, "PDF chars", self.pdf_text_limit, 10)

        checks = ttk.Frame(self, padding=(12, 0, 12, 8))
        checks.grid(row=2, column=0, sticky="new")
        checks.columnconfigure(10, weight=1)
        ttk.Checkbutton(checks, text="No copy", variable=self.no_copy).grid(row=0, column=0, padx=(0, 12))
        ttk.Checkbutton(checks, text="Reprocess", variable=self.reprocess).grid(row=0, column=1, padx=(0, 12))
        ttk.Checkbutton(checks, text="Reset index", variable=self.reset_index).grid(row=0, column=2, padx=(0, 12))
        ttk.Checkbutton(checks, text="PDF as images", variable=self.force_pdf_images).grid(row=0, column=3, padx=(0, 12))
        ttk.Checkbutton(checks, text="Original images", variable=self.no_image_optimize).grid(row=0, column=4, padx=(0, 12))

        self.dry_button = ttk.Button(checks, text="Dry Run", command=lambda: self._start(dry_run=True))
        self.dry_button.grid(row=0, column=5, padx=(8, 6))
        self.start_button = ttk.Button(checks, text="Process", command=lambda: self._start(dry_run=False))
        self.start_button.grid(row=0, column=6, padx=6)
        self.stop_button = ttk.Button(checks, text="Stop", command=self._stop, state="disabled")
        self.stop_button.grid(row=0, column=7, padx=6)
        self.selected_button = ttk.Button(checks, text="Rerun Selected", command=self._rerun_selected)
        self.selected_button.grid(row=0, column=8, padx=6)
        self.bom_button = ttk.Button(checks, text="Build BOM", command=self._build_bom)
        self.bom_button.grid(row=0, column=9, padx=6)
        self.status = tk.StringVar(value="Ready")
        ttk.Label(checks, textvariable=self.status).grid(row=0, column=10, sticky="e")

        body = ttk.PanedWindow(self, orient=tk.VERTICAL)
        body.grid(row=3, column=0, sticky="nsew", padx=12, pady=(0, 12))

        table_frame = ttk.Frame(body)
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        body.add(table_frame, weight=3)

        columns = (
            "status",
            "merchant",
            "date",
            "category",
            "subcategory",
            "total",
            "currency",
            "confidence",
            "mode",
            "kb",
        )
        self.table = ttk.Treeview(table_frame, columns=columns, show="tree headings", height=14, selectmode="extended")
        self.table.heading("#0", text="File")
        self.table.column("#0", width=250, minwidth=160, stretch=True)
        headings = {
            "status": ("Status", 90),
            "merchant": ("Merchant", 160),
            "date": ("Date", 95),
            "category": ("Category", 165),
            "subcategory": ("Subcategory", 155),
            "total": ("Total", 85),
            "currency": ("Currency", 70),
            "confidence": ("Conf.", 70),
            "mode": ("Input", 90),
            "kb": ("KB", 70),
        }
        for name, (label, width) in headings.items():
            self.table.heading(name, text=label)
            self.table.column(name, width=width, minwidth=50, stretch=name in {"merchant", "category", "subcategory"})
        self.table.grid(row=0, column=0, sticky="nsew")
        self.table.bind("<<TreeviewSelect>>", self._show_selected_details)
        yscroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.table.yview)
        yscroll.grid(row=0, column=1, sticky="ns")
        self.table.configure(yscrollcommand=yscroll.set)

        details = ttk.Notebook(body)
        body.add(details, weight=2)
        self.prompt_text = self._text_tab(details, "Gemma Prompt")
        self.response_text = self._text_tab(details, "Gemma Output")
        self.parsed_text = self._text_tab(details, "Parsed JSON")
        self.log_text = self._text_tab(details, "Log")

    def _path_row(
        self,
        parent: ttk.Frame,
        row: int,
        label: str,
        variable: tk.StringVar,
        command: Any,
    ) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=2)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", padx=4, pady=2)
        ttk.Button(parent, text="Browse", command=command).grid(row=row, column=2, sticky="e", pady=2)

    def _small_entry(
        self,
        parent: ttk.Frame,
        label: str,
        variable: tk.StringVar,
        column: int,
    ) -> None:
        ttk.Label(parent, text=label).grid(row=0, column=column, sticky="w", padx=(0, 4))
        ttk.Entry(parent, textvariable=variable, width=8).grid(row=0, column=column + 1, padx=(0, 12))

    def _text_tab(self, notebook: ttk.Notebook, label: str) -> scrolledtext.ScrolledText:
        frame = ttk.Frame(notebook)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        widget = scrolledtext.ScrolledText(frame, wrap="word", height=8)
        widget.grid(row=0, column=0, sticky="nsew")
        notebook.add(frame, text=label)
        return widget

    def _browse_input(self) -> None:
        self._browse_directory(self.input_dir)

    def _browse_output(self) -> None:
        self._browse_directory(self.output_dir)

    def _browse_organized(self) -> None:
        self._browse_directory(self.organized_dir)

    def _browse_directory(self, variable: tk.StringVar) -> None:
        selected = filedialog.askdirectory(initialdir=variable.get() or str(Path.cwd()))
        if selected:
            variable.set(selected)

    def _start(self, dry_run: bool, only_files: list[str] | None = None, force_reprocess: bool = False) -> None:
        if self.worker and self.worker.is_alive():
            return

        try:
            args = self._make_args(dry_run, only_files=only_files, force_reprocess=force_reprocess)
        except ValueError as exc:
            messagebox.showerror("Invalid setting", str(exc))
            return

        self.stop_event.clear()
        if not only_files:
            self._clear_run()
        self._set_running(True)
        if only_files:
            self.status.set(f"Rerunning {len(only_files)} selected receipt(s)...")
        else:
            self.status.set("Dry run..." if dry_run else "Processing...")

        def worker() -> None:
            code = 1
            try:
                code, _results = process_receipts(
                    args,
                    on_event=self.events.put,
                    should_stop=self.stop_event.is_set,
                )
            except Exception as exc:
                self.events.put({"type": "fatal", "message": str(exc)})
            finally:
                self.events.put({"type": "worker_finished", "code": code})

        self.worker = threading.Thread(target=worker, daemon=True)
        self.worker.start()

    def _stop(self) -> None:
        self.stop_event.set()
        self.status.set("Stopping after current receipt...")
        self._log("Stop requested. The current Ollama request has to finish before the run stops.")

    def _rerun_selected(self) -> None:
        selected = list(self.table.selection())
        if not selected:
            messagebox.showinfo("Receipt Organizer", "Select one or more receipts in the table first.")
            return
        self._start(dry_run=False, only_files=selected, force_reprocess=True)

    def _build_bom(self) -> None:
        try:
            output_dir = Path(self.output_dir.get())
            index_path = output_dir / "receipt_index.json"
            html_path = output_dir / "bom.html"
            csv_path = output_dir / "bom.csv"
            summary = build_bom_report(
                index_path=index_path,
                html_path=html_path,
                csv_path=csv_path,
                project=self.project.get() or None,
            )
        except Exception as exc:
            messagebox.showerror("BOM", str(exc))
            return

        self.status.set(f"BOM saved: {html_path}")
        self._log(
            f"BOM saved: {html_path} ({summary['receipt_count']} receipts, "
            f"{summary['item_count']} items, total {summary['total_amount']:.2f})"
        )
        try:
            webbrowser.open(html_path.resolve().as_uri())
        except Exception:
            pass

    def _make_args(
        self,
        dry_run: bool,
        only_files: list[str] | None = None,
        force_reprocess: bool = False,
    ) -> argparse.Namespace:
        return argparse.Namespace(
            input_dir=self.input_dir.get(),
            output_dir=self.output_dir.get(),
            organized_dir=self.organized_dir.get(),
            project=self.project.get(),
            index_file=None,
            model=self.model.get(),
            ollama_host=self.ollama_host.get(),
            timeout=self._int_setting("Timeout", self.timeout, minimum=1),
            num_ctx=self._int_setting("Context", self.num_ctx, minimum=0),
            num_predict=self._int_setting("Max output", self.num_predict, minimum=0),
            model_retries=1,
            no_json_repair=False,
            limit=None,
            only_file=only_files,
            rerun_file=None,
            max_pdf_pages=4,
            max_pdf_text_pages=20,
            pdf_dpi=120,
            image_max_side=self._int_setting("Image side", self.image_max_side, minimum=0),
            image_quality=self._int_setting("Quality", self.image_quality, minimum=30, maximum=95),
            no_image_optimize=self.no_image_optimize.get(),
            pdf_text_limit=self._int_setting("PDF chars", self.pdf_text_limit, minimum=0),
            min_pdf_text_chars=60,
            force_pdf_images=self.force_pdf_images.get(),
            no_copy=self.no_copy.get(),
            reprocess=self.reprocess.get() or force_reprocess,
            reset_index=self.reset_index.get() and not only_files,
            dry_run=dry_run,
        )

    def _int_setting(
        self,
        label: str,
        variable: tk.StringVar,
        minimum: int,
        maximum: int | None = None,
    ) -> int:
        try:
            value = int(variable.get())
        except ValueError as exc:
            raise ValueError(f"{label} must be a whole number.") from exc
        if value < minimum:
            raise ValueError(f"{label} must be at least {minimum}.")
        if maximum is not None and value > maximum:
            raise ValueError(f"{label} must be at most {maximum}.")
        return value

    def _clear_run(self) -> None:
        for item in self.table.get_children():
            self.table.delete(item)
        self.row_details.clear()
        self._replace_text(self.prompt_text, "")
        self._replace_text(self.response_text, "")
        self._replace_text(self.parsed_text, "")
        self._replace_text(self.log_text, "")

    def _set_running(self, running: bool) -> None:
        state = "disabled" if running else "normal"
        self.start_button.configure(state=state)
        self.dry_button.configure(state=state)
        self.selected_button.configure(state=state)
        self.bom_button.configure(state=state)
        self.stop_button.configure(state="normal" if running else "disabled")

    def _drain_events(self) -> None:
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            self._handle_event(event)
        self.after(100, self._drain_events)

    def _handle_event(self, event: dict[str, Any]) -> None:
        event_type = event["type"]
        if event_type == "scan":
            self._log(
                f"Found {event['file_count']} receipt file(s). "
                f"Loaded {event['index_count']} indexed file(s)."
            )
        elif event_type == "dry_run_file":
            self._upsert_basic_row(event["path"], event["status"])
            self._log(f"{event['status']}: {event['path']}")
        elif event_type in {"processing", "retrying", "reprocessing_stale"}:
            if event_type == "retrying":
                label = "retrying"
            elif event_type == "reprocessing_stale":
                label = "reprocessing category"
            else:
                label = "processing"
            self._upsert_basic_row(event["path"], label)
            self._log(f"[{event['index']}/{event['total']}] {label}: {event['path']}")
        elif event_type == "prepared":
            details = self.row_details.setdefault(event["path"], {})
            details["prompt"] = event.get("prompt") or ""
            self._upsert_basic_row(
                event["path"],
                "prepared",
                mode=event.get("input_mode"),
                kb=self._kb(event.get("image_bytes")),
            )
            self._refresh_details_if_selected(event["path"])
        elif event_type == "model_response":
            details = self.row_details.setdefault(event["path"], {})
            details["response"] = event.get("raw_response") or ""
            self._refresh_details_if_selected(event["path"])
        elif event_type == "json_repair":
            self._log(f"repairing malformed JSON: {Path(event['path']).name}")
        elif event_type == "model_retry":
            self._log(f"retrying model output {event['attempt']}: {Path(event['path']).name}")
        elif event_type == "text_fallback":
            self._log(f"using deterministic PDF text fallback: {Path(event['path']).name}")
        elif event_type in {"result", "skipped", "error"}:
            receipt = event["receipt"]
            status = "skipped" if event_type == "skipped" else receipt.get("status", event_type)
            self._upsert_receipt_row(event["path"], status, receipt)
            details = self.row_details.setdefault(event["path"], {})
            details["receipt"] = receipt
            details["prompt"] = receipt.get("raw_model_prompt") or details.get("prompt") or ""
            details["response"] = receipt.get("raw_model_response") or details.get("response") or ""
            self._refresh_details_if_selected(event["path"])
            if event_type == "error":
                self._log(f"ERROR {event['path']}: {event.get('message')}")
            else:
                self._log(
                    f"{status}: {Path(event['path']).name} -> "
                    f"{receipt.get('category')} / {receipt.get('subcategory')}"
                )
        elif event_type == "outputs_updated":
            self.status.set(f"Saved {event['csv_path']}")
        elif event_type == "done":
            self.status.set(
                f"Done: {event['processed']} processed, "
                f"{event['skipped']} skipped, {event['errors']} error(s)"
            )
            self._log(f"Wrote {event['json_path']}")
            self._log(f"Wrote {event['csv_path']}")
            self._log(f"Updated {event['index_path']}")
        elif event_type == "stopped":
            self._log(f"Stopped after {event['processed']} file(s).")
        elif event_type == "no_files":
            self.status.set("No supported receipts found")
            self._log(f"No supported receipt files found in {event['input_dir']}.")
        elif event_type == "fatal":
            self.status.set("Error")
            self._log(f"ERROR: {event['message']}")
            messagebox.showerror("Receipt Organizer", event["message"])
        elif event_type == "worker_finished":
            self._set_running(False)
            if self.status.get().startswith("Processing") or self.status.get().startswith("Dry run"):
                self.status.set("Finished")

    def _upsert_basic_row(
        self,
        path: str,
        status: str,
        mode: Any = "",
        kb: Any = "",
    ) -> None:
        values = (status, "", "", "", "", "", "", "", mode or "", kb or "")
        if self.table.exists(path):
            current = list(self.table.item(path, "values"))
            while len(current) < len(values):
                current.append("")
            current[0] = status
            if mode:
                current[8] = mode
            if kb:
                current[9] = kb
            self.table.item(path, values=current)
        else:
            self.table.insert("", "end", iid=path, text=Path(path).name, values=values)

    def _upsert_receipt_row(self, path: str, status: str, receipt: dict[str, Any]) -> None:
        values = (
            status,
            receipt.get("merchant") or "",
            receipt.get("date") or "",
            receipt.get("category") or "",
            receipt.get("subcategory") or "",
            self._amount(receipt.get("total_amount")),
            receipt.get("currency") or "",
            self._confidence(receipt.get("confidence")),
            receipt.get("input_mode") or "",
            self._kb(receipt.get("image_bytes")),
        )
        if self.table.exists(path):
            self.table.item(path, values=values)
        else:
            self.table.insert("", "end", iid=path, text=Path(path).name, values=values)

    def _show_selected_details(self, _event: Any = None) -> None:
        selected = self.table.selection()
        if not selected:
            return
        self._show_details(selected[0])

    def _refresh_details_if_selected(self, path: str) -> None:
        selected = self.table.selection()
        if selected and selected[0] == path:
            self._show_details(path)

    def _show_details(self, path: str) -> None:
        details = self.row_details.get(path, {})
        receipt = details.get("receipt")
        self._replace_text(self.prompt_text, details.get("prompt") or "No prompt available yet.")
        self._replace_text(self.response_text, details.get("response") or "No Gemma output available yet.")
        if receipt:
            self._replace_text(self.parsed_text, json.dumps(receipt, indent=2, ensure_ascii=False))
        else:
            self._replace_text(self.parsed_text, "No parsed result available yet.")

    def _replace_text(self, widget: scrolledtext.ScrolledText, text: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", tk.END)
        widget.insert(tk.END, text)
        widget.configure(state="normal")

    def _log(self, message: str) -> None:
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)

    def _amount(self, value: Any) -> str:
        if isinstance(value, int | float):
            return f"{value:.2f}"
        return ""

    def _confidence(self, value: Any) -> str:
        if isinstance(value, int | float):
            return f"{value:.2f}"
        return ""

    def _kb(self, value: Any) -> str:
        if isinstance(value, int | float) and value:
            return f"{value / 1024:.0f}"
        return ""


def main() -> None:
    app = ReceiptOrganizerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
