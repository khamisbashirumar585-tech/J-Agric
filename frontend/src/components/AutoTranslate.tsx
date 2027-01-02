import { useEffect } from "react";
import { useI18n } from "../lib/i18n";

/**
 * Turns the words on the screen into Hausa without every page having to wrap each label.
 * It only swaps a piece of text when the WHOLE text matches a known English line, so names, numbers and
 * anything a person typed are left alone. The English text is remembered, so switching back restores it.
 */
const ATTRIBUTES = ["placeholder", "aria-label", "title", "alt"] as const;
const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "TEXTAREA", "NOSCRIPT", "CODE", "PRE"]);

type Remembered = { english: string; shown: string };

function blocked(node: Node): boolean {
  const element = node instanceof Element ? node : node.parentElement;
  if (!element) return true;
  if (SKIP_TAGS.has(element.tagName)) return true;
  return element.closest('[translate="no"], [contenteditable="true"]') !== null;
}

export default function AutoTranslate() {
  const { lang, lookup, wordingVersion } = useI18n();

  useEffect(() => {
    const root = document.getElementById("root");
    if (!root) return;
    const texts = new WeakMap<Node, Remembered>();
    const attrs = new WeakMap<Element, Map<string, Remembered>>();
    const touchedTexts = new Set<Text>();
    const touchedElements = new Set<Element>();

    const find = (raw: string): string | undefined => {
      const key = raw.replace(/\s+/g, " ").trim();
      return key ? lookup(key) : undefined;
    };

    function translateText(node: Text) {
      if (blocked(node)) return;
      const current = node.nodeValue ?? "";
      const known = texts.get(node);
      if (known && known.shown === current) return; // our own change
      const hausa = find(current);
      if (!hausa) {
        texts.delete(node);
        return;
      }
      const lead = current.match(/^\s*/)?.[0] ?? "";
      const tail = current.match(/\s*$/)?.[0] ?? "";
      const shown = lead + hausa + tail;
      texts.set(node, { english: current, shown });
      touchedTexts.add(node);
      node.nodeValue = shown;
    }

    function translateAttributes(element: Element) {
      if (blocked(element)) return;
      for (const name of ATTRIBUTES) {
        const current = element.getAttribute(name);
        if (current === null) continue;
        const map = attrs.get(element) ?? new Map<string, Remembered>();
        const known = map.get(name);
        if (known && known.shown === current) continue;
        const hausa = find(current);
        if (!hausa) {
          map.delete(name);
          continue;
        }
        map.set(name, { english: current, shown: hausa });
        attrs.set(element, map);
        touchedElements.add(element);
        element.setAttribute(name, hausa);
      }
    }

    function walk(start: Node) {
      if (start.nodeType === Node.TEXT_NODE) {
        translateText(start as Text);
        return;
      }
      if (!(start instanceof Element)) return;
      if (SKIP_TAGS.has(start.tagName) || start.getAttribute("translate") === "no") return;
      translateAttributes(start);
      const iterator = document.createNodeIterator(start, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
      let node = iterator.nextNode();
      while (node) {
        if (node instanceof Text) translateText(node);
        else if (node instanceof Element && node !== start) translateAttributes(node);
        node = iterator.nextNode();
      }
    }

    function restore() {
      for (const node of touchedTexts) {
        const known = texts.get(node);
        if (known && node.nodeValue === known.shown) node.nodeValue = known.english;
      }
      for (const element of touchedElements) {
        for (const [name, known] of attrs.get(element) ?? []) {
          if (element.getAttribute(name) === known.shown) element.setAttribute(name, known.english);
        }
      }
      touchedTexts.clear();
      touchedElements.clear();
    }

    if (lang !== "ha") return undefined;

    walk(root);
    const observer = new MutationObserver((records) => {
      for (const record of records) {
        if (record.type === "characterData") translateText(record.target as Text);
        else if (record.type === "attributes") translateAttributes(record.target as Element);
        else record.addedNodes.forEach((added) => walk(added));
      }
    });
    observer.observe(root, {
      subtree: true,
      childList: true,
      characterData: true,
      attributes: true,
      attributeFilter: [...ATTRIBUTES],
    });
    return () => {
      observer.disconnect();
      restore();
    };
  }, [lang, lookup, wordingVersion]);

  return null;
}
