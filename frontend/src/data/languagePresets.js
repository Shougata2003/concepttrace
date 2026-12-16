export const LANGUAGE_PRESETS = [
  { id: "python", label: "Python", parserLabel: "Python ast.parse" },
  { id: "c", label: "C", parserLabel: "Tree-sitter C CST" },
  { id: "cpp", label: "C++", parserLabel: "Tree-sitter C++ CST" },
  { id: "java", label: "Java", parserLabel: "Tree-sitter Java CST" },
  { id: "javascript", label: "JavaScript", parserLabel: "Tree-sitter JS CST" },
  { id: "rust", label: "Rust", parserLabel: "Tree-sitter Rust CST" },
  { id: "go", label: "Go", parserLabel: "Tree-sitter Go CST" },
  { id: "typescript", label: "TypeScript", parserLabel: "Tree-sitter TS CST" },
];

export const LANGUAGE_MAP = Object.fromEntries(
  LANGUAGE_PRESETS.map((preset) => [preset.id, preset])
);
