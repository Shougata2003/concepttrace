import { useMemo, useRef, useState } from "react";
import { LANGUAGE_MAP, LANGUAGE_PRESETS } from "../data/languagePresets.js";

export default function CodeEditor({
  language = "python",
  onLanguageChange,
  sourceCode,
  onChange,
  evidence = [],
}) {
  const activeLang = LANGUAGE_MAP[language] || LANGUAGE_MAP.python;
  const textareaRef = useRef(null);
  const [clipboardMsg, setClipboardMsg] = useState(null);

  const lines = useMemo(() => {
    const split = (sourceCode || "").split("\n");
    return split.length > 0 ? split : [""];
  }, [sourceCode]);

  const highlightedLines = useMemo(() => {
    const set = new Set();
    for (const item of evidence) {
      for (let ln = item.start_line; ln <= item.end_line; ln += 1) {
        set.add(ln);
      }
    }
    return set;
  }, [evidence]);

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
              const isHighlighted = highlightedLines.has(lineNo);
              return (
                <span
                  key={lineNo}
                  className={`line-num ${isHighlighted ? "line-num-highlighted" : ""}`}
                  title={isHighlighted ? "AST/CST evidence detected on this line" : undefined}
                >
                  {lineNo}
                </span>
              );
            })}
          </div>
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
          <textarea
            ref={textareaRef}
            id="python-source-editor"
            className="code-textarea"
            spellCheck={false}
            value={sourceCode}
            onChange={(e) => onChange(e.target.value)}
            placeholder="Write or paste your code here (Python, C, C++, Java, JavaScript, Rust, Go, or TypeScript)..."
          />
        </div>
      </div>
    </section>
  );
}
