import { useMemo, useRef, useState } from "react";
import { LANGUAGE_MAP, LANGUAGE_PRESETS } from "../data/languagePresets.js";
import { tokenizeCodeLines } from "../utils/syntaxHighlighter.js";

const INDENT = "    ";

export default function CodeEditor({
  language = "python",
  onLanguageChange,
  sourceCode,
  onChange,
  evidence = [],
  issues = [],
}) {
  const activeLang = LANGUAGE_MAP[language] || LANGUAGE_MAP.python;
  const textareaRef = useRef(null);
  const highlightRef = useRef(null);
  const escapeExitRef = useRef(false);
  const [clipboardMsg, setClipboardMsg] = useState(null);

  const lines = useMemo(() => {
    const split = (sourceCode || "").split("\n");
    return split.length > 0 ? split : [""];
  }, [sourceCode]);

  const tokenLines = useMemo(
    () => tokenizeCodeLines(sourceCode, language),
    [sourceCode, language]
  );

  const highlightedLines = useMemo(() => {
    const set = new Set();
    for (const item of evidence) {
      for (let ln = item.start_line; ln <= item.end_line; ln += 1) {
        set.add(ln);
      }
    }
    return set;
  }, [evidence]);

  const issueMap = useMemo(() => {
    const map = new Map();
    for (const issue of issues) {
      if (issue?.line) {
        const list = map.get(issue.line) || [];
        list.push(issue);
        map.set(issue.line, list);
      }
    }
    return map;
  }, [issues]);

  const editorHeightPx = Math.max(310, Math.round(lines.length * 15 * 1.75 + 26));

  const syncScroll = (target) => {
    if (highlightRef.current) {
      highlightRef.current.scrollTop = target.scrollTop;
      highlightRef.current.scrollLeft = target.scrollLeft;
    }
  };

  const restoreSelection = (start, end) => {
    window.requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (!el) {
        return;
      }
      el.focus();
      el.setSelectionRange(start, end);
      syncScroll(el);
    });
  };

  const handleKeyDown = (e) => {
    if (e.key === "Escape") {
      escapeExitRef.current = true;
      return;
    }

    if (e.key === "Tab") {
      if (escapeExitRef.current) {
        escapeExitRef.current = false;
        return;
      }
      e.preventDefault();
      const el = e.currentTarget;
      const value = sourceCode || "";
      const start = el.selectionStart;
      const end = el.selectionEnd;

      if (!e.shiftKey) {
        if (start === end) {
          const nextValue = value.slice(0, start) + INDENT + value.slice(end);
          onChange(nextValue);
          restoreSelection(start + INDENT.length, start + INDENT.length);
          return;
        }

        const lineStart = value.lastIndexOf("\n", start - 1) + 1;
        const selectedBlock = value.slice(lineStart, end);
        const blockLines = selectedBlock.split("\n");
        const indentedBlock = blockLines.map((ln) => INDENT + ln).join("\n");
        const nextValue = value.slice(0, lineStart) + indentedBlock + value.slice(end);
        const nextStart = start + INDENT.length;
        const nextEnd = end + INDENT.length * blockLines.length;
        onChange(nextValue);
        restoreSelection(nextStart, nextEnd);
        return;
      }

      // Shift+Tab: outdent up to 4 spaces (or 1 tab) on current/selected lines.
      const lineStart = value.lastIndexOf("\n", start - 1) + 1;
      const selectedBlock = value.slice(lineStart, end);
      const blockLines = selectedBlock.split("\n");
      let firstRemoved = 0;
      let totalRemoved = 0;
      const outdentedLines = blockLines.map((ln, idx) => {
        let removed = 0;
        let updated = ln;
        if (ln.startsWith(INDENT)) {
          removed = 4;
          updated = ln.slice(4);
        } else if (ln.startsWith("\t")) {
          removed = 1;
          updated = ln.slice(1);
        } else {
          const leadingSpaces = ln.match(/^ {1,3}/);
          if (leadingSpaces) {
            removed = leadingSpaces[0].length;
            updated = ln.slice(removed);
          }
        }
        if (idx === 0) {
          firstRemoved = removed;
        }
        totalRemoved += removed;
        return updated;
      });
      const nextValue = value.slice(0, lineStart) + outdentedLines.join("\n") + value.slice(end);
      const nextStart = Math.max(lineStart, start - firstRemoved);
      const nextEnd = Math.max(nextStart, end - totalRemoved);
      onChange(nextValue);
      restoreSelection(nextStart, nextEnd);
      return;
    }

    escapeExitRef.current = false;

    if (e.key === "Enter") {
      e.preventDefault();
      const el = e.currentTarget;
      const value = sourceCode || "";
      const start = el.selectionStart;
      const end = el.selectionEnd;

      const lineStart = value.lastIndexOf("\n", start - 1) + 1;
      const currentLineBeforeCaret = value.slice(lineStart, start);
      const indentMatch = currentLineBeforeCaret.match(/^[ \t]*/);
      const baseIndent = indentMatch ? indentMatch[0] : "";
      const trimmedBefore = currentLineBeforeCaret.trimEnd();
      const prevChar = trimmedBefore.slice(-1);
      const nextChar = value[end] || "";

      if (prevChar === "{" && nextChar === "}") {
        const insertion = `\n${baseIndent}${INDENT}\n${baseIndent}`;
        const nextValue = value.slice(0, start) + insertion + value.slice(end);
        const caretPos = start + 1 + baseIndent.length + INDENT.length;
        onChange(nextValue);
        restoreSelection(caretPos, caretPos);
        return;
      }

      const extraIndent = prevChar === "{" || prevChar === ":" ? INDENT : "";
      const insertion = `\n${baseIndent}${extraIndent}`;
      const nextValue = value.slice(0, start) + insertion + value.slice(end);
      const caretPos = start + insertion.length;
      onChange(nextValue);
      restoreSelection(caretPos, caretPos);
    }
  };

  const handlePaste = async () => {
    setClipboardMsg(null);
    try {
      if (navigator.clipboard?.readText) {
        const text = await navigator.clipboard.readText();
        if (text) {
          onChange(text);
          setClipboardMsg("Pasted from clipboard.");
          return;
        }
      }
    } catch {
      // Clipboard read denied; focus textarea so Ctrl+V works immediately.
    }
    textareaRef.current?.focus();
    setClipboardMsg("Focus placed in editor — press Ctrl+V (Cmd+V) to paste.");
  };

  const handleCopy = async () => {
    setClipboardMsg(null);
    if (!sourceCode) {
      return;
    }
    try {
      await navigator.clipboard?.writeText(sourceCode);
      setClipboardMsg("Copied code to clipboard.");
    } catch {
      setClipboardMsg("Unable to copy automatically — select text in editor to copy.");
    }
  };

  return (
    <section className="panel" aria-labelledby="code-editor-heading">
      <div className="panel-header">
        <h2 id="code-editor-heading" className="panel-title">
          {activeLang.label} Source Workspace
        </h2>
        <span style={{ fontSize: "0.84rem", color: "var(--text-secondary)" }}>
          {lines.length} line(s) · {activeLang.parserLabel}
        </span>
      </div>

      {/* Language Selector Bar */}
      <div
        className="language-bar"
        role="tablist"
        aria-label="Target programming language"
      >
        {LANGUAGE_PRESETS.map((preset) => (
          <button
            key={preset.id}
            type="button"
            role="tab"
            className="lang-pill"
            aria-selected={language === preset.id}
            onClick={() => onLanguageChange?.(preset.id)}
          >
            {preset.label}
          </button>
        ))}
      </div>

      {/* Crisp Clipboard & Clear Toolbar */}
      <div className="preset-toolbar" role="group" aria-label="Editor clipboard controls">
        <button type="button" className="btn" onClick={handlePaste}>
          Paste Code
        </button>
        <button
          type="button"
          className="btn"
          disabled={!sourceCode}
          onClick={handleCopy}
        >
          Copy Code
        </button>
        <button
          type="button"
          className="btn"
          disabled={!sourceCode}
          onClick={() => {
            onChange("");
            setClipboardMsg(null);
            textareaRef.current?.focus();
          }}
        >
          Clear
        </button>
        {clipboardMsg && (
          <span
            role="status"
            style={{ fontSize: "0.8rem", color: "var(--accent-blue)", alignSelf: "center" }}
          >
            {clipboardMsg}
          </span>
        )}
      </div>

      <div className="code-editor-shell">
        <div className="code-editor-grid">
          <div className="line-gutter" aria-hidden="true">
            {lines.map((_, idx) => {
              const lineNo = idx + 1;
              const lineIssues = issueMap.get(lineNo);
              const isHighlighted = highlightedLines.has(lineNo);
              const titleText = lineIssues
                ? lineIssues.map((it) => `${it.category}: ${it.message}`).join(" | ")
                : isHighlighted
                  ? "AST/CST evidence detected on this line"
                  : undefined;

              return (
                <span
                  key={lineNo}
                  className={`line-num ${
                    lineIssues
                      ? "line-num-error"
                      : isHighlighted
                        ? "line-num-highlighted"
                        : ""
                  }`}
                  title={titleText}
                >
                  {lineNo}
                </span>
              );
            })}
          </div>

          <div className="code-overlay-wrap" style={{ minHeight: `${editorHeightPx}px` }}>
            <label
              htmlFor="python-source-editor"
              className="sr-only"
              style={{
                position: "absolute",
                width: 1,
                height: 1,
                overflow: "hidden",
                clip: "rect(0 0 0 0)",
              }}
            >
              {activeLang.label} source code
            </label>

            <pre
              ref={highlightRef}
              className="code-highlight-layer"
              aria-hidden="true"
            >
              <code>
                {sourceCode
                  ? tokenLines.map((lineTokens, idx) => {
                      const lineNo = idx + 1;
                      const lineIssues = issueMap.get(lineNo);
                      const errorTitle = lineIssues
                        ? lineIssues.map((it) => `${it.category}: ${it.message}`).join(" | ")
                        : undefined;
                      return (
                        <span
                          key={lineNo}
                          className={`code-highlight-line ${lineIssues ? "code-line-error" : ""}`}
                          title={errorTitle}
                        >
                          {lineTokens.length > 0
                            ? lineTokens.map((tok, tIdx) => (
                                <span key={tIdx} className={`tok-${tok.type}`}>
                                  {tok.text}
                                </span>
                              ))
                            : " "}
                        </span>
                      );
                    })
                  : null}
              </code>
            </pre>

            <textarea
              ref={textareaRef}
              id="python-source-editor"
              className="code-textarea"
              style={{ height: `${editorHeightPx}px` }}
              spellCheck={false}
              autoCapitalize="off"
              autoComplete="off"
              autoCorrect="off"
              value={sourceCode}
              onChange={(e) => onChange(e.target.value)}
              onKeyDown={handleKeyDown}
              onScroll={(e) => syncScroll(e.currentTarget)}
              onBlur={() => {
                escapeExitRef.current = false;
              }}
              placeholder="Write or paste your code here (Python, C, C++, Java, JavaScript, Rust, Go, or TypeScript)..."
            />
          </div>
        </div>

        <div className="code-editor-footer">
          <span>Tab: indent (4 spaces) · Shift+Tab: outdent · Esc then Tab: exit editor</span>
          {issues.length > 0 && (
            <span style={{ color: "var(--accent-red)", fontWeight: 600 }}>
              {issues.length} diagnostic issue(s) underlined in red
            </span>
          )}
        </div>
      </div>
    </section>
  );
}
