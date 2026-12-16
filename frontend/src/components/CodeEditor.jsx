import { useMemo } from "react";

export const LINKED_LIST_SAMPLE_CODE = `class Node:
    def __init__(self, data):
        self.data = data
        self.next = None


def traverse(head):
    temp = head
    while temp.next is not None:
        print(temp.data)
        temp = temp.next
`;

export const STUDENT_A_PRESET_ANSWER =
  "It prints the final node data (20) instead of skipping it, exits with temp == None instead of stopping on the tail node, and an empty list head = None runs safely without an AttributeError.";

export const STUDENT_B_PRESET_ANSWER =
  "It moves through the list and prints the last node";

export default function CodeEditor({
  sourceCode,
  onChange,
  evidence = [],
  onSelectPresetAnswer,
  activePreset,
}) {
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
          Python Source Workspace
        </h2>
        <span style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
          {lines.length} line(s) · Static AST only
        </span>
      </div>

      <div className="preset-toolbar" role="group" aria-label="Demo presets">
        <button
          type="button"
          className="btn"
          onClick={() => onChange(LINKED_LIST_SAMPLE_CODE)}
        >
          Load Linked-List Sample
        </button>
        <button
          type="button"
          className={`btn ${activePreset === "student_a" ? "btn-green" : ""}`}
          onClick={() => {
            onChange(LINKED_LIST_SAMPLE_CODE);
            onSelectPresetAnswer?.("student_a", STUDENT_A_PRESET_ANSWER);
          }}
        >
          Preset: Student A (Deep Reasoner)
        </button>
        <button
          type="button"
          className={`btn ${activePreset === "student_b" ? "btn-amber" : ""}`}
          onClick={() => {
            onChange(LINKED_LIST_SAMPLE_CODE);
            onSelectPresetAnswer?.("student_b", STUDENT_B_PRESET_ANSWER);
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
                  title={isHighlighted ? "AST evidence detected on this line" : undefined}
                >
                  {lineNo}
                </span>
              );
            })}
          </div>
          <label htmlFor="python-source-editor" className="sr-only" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>
            Python source code
          </label>
          <textarea
            id="python-source-editor"
            className="code-textarea"
            spellCheck={false}
            value={sourceCode}
            onChange={(e) => onChange(e.target.value)}
            placeholder="# Paste Python code or click Load Linked-List Sample..."
          />
        </div>
      </div>
    </section>
  );
}
