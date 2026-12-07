"use client";

// A text with fields (ADR-0024): like "Postazione [Postazione] presso [Centro
// commerciale]", but the fields show as tags and not as brackets. They are
// inserted with a click on the buttons below, where the cursor is, and removed
// with the Delete key like a letter.
//
// Underneath it is a <div contenteditable>: React does not render it (it would
// get confused with what the user types), this component builds it by hand.
// Always with createElement and textContent, never innerHTML: the saved text
// cannot become code in the page (XSS). The form gets the plain text with
// brackets, the one the backend can read (render_text in
// services/core/app/contracts/pdf.py).
import { type ClipboardEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";

import Icon from "./icons";

const FIELD = /\[([^[\]]+)\]/g;

type Props = {
  name: string;
  defaultValue: string;
  // The fields that can be used, as the user writes them: "Operatore"...
  fields: string[];
  label: string;
  maxLength?: number;
  // Sample values for the preview under the field: "Operatore" → "Gelateria
  // Rossi".
  examples?: Record<string, string>;
};

export default function FieldTemplate({ name, defaultValue, fields, label, maxLength = 1000, examples }: Props) {
  const editor = useRef<HTMLDivElement>(null);
  // Where the cursor last was in the text: clicking a button the text loses the
  // cursor, and the field must go there and not to the start.
  const caret = useRef<Range | null>(null);
  const [value, setValue] = useState(defaultValue);

  // The saved text becomes text and tags, only once at the start.
  useEffect(() => {
    const root = editor.current;
    if (!root) return;
    root.replaceChildren();
    let last = 0;
    for (const match of defaultValue.matchAll(FIELD)) {
      if (match.index > last) root.append(defaultValue.slice(last, match.index));
      root.append(fields.includes(match[1]) ? chip(match[1]) : match[0]);
      last = match.index + match[0].length;
    }
    if (last < defaultValue.length) root.append(defaultValue.slice(last));
    pad(root);
  }, [defaultValue, fields]);

  function sync() {
    if (editor.current) {
      pad(editor.current);
      setValue(serialize(editor.current));
    }
    remember();
  }

  function remember() {
    const root = editor.current;
    const selection = window.getSelection();
    if (!root || !selection?.rangeCount) return;
    const range = selection.getRangeAt(0);
    if (root.contains(range.commonAncestorContainer)) caret.current = range.cloneRange();
  }

  function insertAtCaret(node: Node, range: Range | null) {
    const root = editor.current;
    if (!root) return;
    const selection = window.getSelection();
    // Never written in the text: the field goes at the end.
    if (!range || !root.contains(range.commonAncestorContainer)) {
      range = document.createRange();
      range.selectNodeContents(root);
      range.collapse(false);
    }
    range.deleteContents();
    range.insertNode(node);
    range.setStartAfter(node);
    range.collapse(true);
    selection?.removeAllRanges();
    selection?.addRange(range);
    pad(root);
    sync();
  }

  function insertField(field: string) {
    const saved = caret.current;
    editor.current?.focus();
    insertAtCaret(chip(field), saved);
  }

  // A single line: Enter does not add a newline. Pasting brings in only the
  // text, without the formatting (or the code) of where it was copied from.
  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Enter") event.preventDefault();
  }

  function onPaste(event: ClipboardEvent<HTMLDivElement>) {
    event.preventDefault();
    const text = event.clipboardData.getData("text/plain").replace(/\s+/g, " ");
    const selection = window.getSelection();
    insertAtCaret(document.createTextNode(text), selection?.rangeCount ? selection.getRangeAt(0) : null);
  }

  const tooLong = value.length > maxLength;

  return (
    <div className="flex flex-col gap-2">
      <span id={`${name}-label`} className="text-[11px] font-semibold text-neutral-500">
        {label}
      </span>
      <input type="hidden" name={name} value={value} />
      <div
        ref={editor}
        role="textbox"
        aria-labelledby={`${name}-label`}
        aria-multiline="false"
        contentEditable
        suppressContentEditableWarning
        spellCheck={false}
        onInput={sync}
        onKeyUp={remember}
        onMouseUp={remember}
        onBlur={remember}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
        className="field-template"
      />
      <div className="flex flex-wrap items-center gap-1.5" aria-label="Inserisci un campo">
        <span className="mr-1 text-[11px] text-neutral-400">Inserisci:</span>
        {fields.map((field) => (
          <button key={field} type="button" onClick={() => insertField(field)} className="field-button">
            <Icon name="piu" size={12} />
            {field}
          </button>
        ))}
      </div>
      <p className="text-xs text-neutral-500">
        Le etichette nere si riempiono da sole in ogni proforma con i dati del contratto: scrivi solo il testo fisso intorno.
      </p>
      {examples && (
        <p className="rounded-lg bg-neutral-50 px-3 py-2 text-xs text-neutral-600">
          <span className="font-semibold text-neutral-900">Esempio: </span>
          {value.replace(FIELD, (all, field: string) => examples[field] ?? all)}
        </p>
      )}
      {tooLong && <p className="text-xs text-bad-ink">Al massimo {maxLength} caratteri.</p>}
    </div>
  );
}

function chip(field: string): HTMLElement {
  const element = document.createElement("span");
  element.contentEditable = "false";
  element.dataset.field = field;
  element.className = "field-chip";
  element.textContent = field;
  return element;
}

// An invisible space before and after the tags when there is no text: browsers
// cannot place the cursor after a non-editable element at the end (or before
// it, at the start), and the field looked stuck. The backend never sees it:
// serialize removes it.
const INVISIBLE = "\u200b";

function pad(root: HTMLElement) {
  for (const node of Array.from(root.childNodes)) {
    if (!(node instanceof HTMLElement && node.dataset.field)) continue;
    if (!node.nextSibling || node.nextSibling.nodeType !== Node.TEXT_NODE) node.after(INVISIBLE);
    if (!node.previousSibling || node.previousSibling.nodeType !== Node.TEXT_NODE) node.before(INVISIBLE);
  }
}

function serialize(root: Node): string {
  let text = "";
  for (const node of Array.from(root.childNodes)) {
    if (node instanceof HTMLElement && node.dataset.field) text += `[${node.dataset.field}]`;
    else if (node.nodeType === Node.TEXT_NODE) text += node.textContent ?? "";
    else if (node instanceof HTMLElement && node.tagName !== "BR") text += serialize(node);
  }
  return text.replace(/\u00a0/g, " ").replace(/\u200b/g, "");
}
