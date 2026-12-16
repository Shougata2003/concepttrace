import { useMemo } from "react";
import {
  LANGUAGE_MAP,
  LANGUAGE_PRESETS,
  TOPIC_PRESETS,
  getTopicCode,
} from "../data/languagePresets.js";

export const LINKED_LIST_SAMPLE_CODE = LANGUAGE_MAP.python.linkedListCode;
export const STUDENT_A_PRESET_ANSWER = LANGUAGE_MAP.python.studentAAnswer;
export const STUDENT_B_PRESET_ANSWER = LANGUAGE_MAP.python.studentBAnswer;

export default function CodeEditor({
  language = "python",
  onLanguageChange,
  topicId = "linked_list",
  onTopicChange,
  sourceCode,
  onChange,
  evidence = [],
  onSelectPresetAnswer,
  activePreset,
}) {
  const activeLang = LANGUAGE_MAP[language] || LANGUAGE_MAP.python;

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

  return (
    <section className="panel" aria-labelledby="code-editor-heading">
      <div className="panel-header">
        <h2 id="code-editor-heading" className="panel-title">
          {activeLang.label} Source Workspace
        </h2>
        <span style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
          {lines.length} line(s) · {activeLang.parserLabel}
        </span>
      </div>

      {/* Prominent Language Selector Bar */}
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

      {/* Multi-Topic Starter Library */}
      <div className="preset-toolbar" role="group" aria-label="Algorithm topic starters">
        {TOPIC_PRESETS.map((topic) => (
          <button
            key={topic.id}
            type="button"
            className={`btn ${topicId === topic.id ? "btn-primary" : ""}`}
            style={{ padding: "0.32rem 0.65rem", fontSize: "0.78rem" }}
            onClick={() => {
              onTopicChange?.(topic.id);
              onChange(getTopicCode(language, topic.id));
            }}
          >
            {topic.label}
          </button>
        ))}
      </div>

      <div className="preset-toolbar" role="group" aria-label="Demo presets">
        <button
          type="button"
          className="btn"
          onClick={() => {
            onTopicChange?.("linked_list");
            onChange(activeLang.linkedListCode);
          }}
        >
          Load Linked-List Sample
        </button>
        <button
          type="button"
          className={`btn ${activePreset === "student_a" ? "btn-green" : ""}`}
          onClick={() => {
            onTopicChange?.("linked_list");
            onChange(activeLang.linkedListCode);
            onSelectPresetAnswer?.("student_a", activeLang.studentAAnswer);
          }}
        >
          Preset: Student A (Deep Reasoner)
        </button>
        <button
          type="button"
          className={`btn ${activePreset === "student_b" ? "btn-amber" : ""}`}
          onClick={() => {
            onTopicChange?.("linked_list");
            onChange(activeLang.linkedListCode);
            onSelectPresetAnswer?.("student_b", activeLang.studentBAnswer);
          }}
        >
          Preset: Student B (Surface Gap)
        </button>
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
            id="python-source-editor"
            className="code-textarea"
            spellCheck={false}
            value={sourceCode}
            onChange={(e) => onChange(e.target.value)}
            placeholder={`Paste ${activeLang.label} code or pick a topic preset...`}
          />
        </div>
      </div>
    </section>
  );
}
