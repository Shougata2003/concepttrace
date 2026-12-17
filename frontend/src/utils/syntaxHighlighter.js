/**
 * Zero-XSS deterministic syntax tokenizer supporting all 8 ConceptTrace languages.
 * Returns structured { type, text } tokens rendered strictly as React <span> elements.
 */

const CONTROL_KEYWORDS = new Set([
  "return",
  "if",
  "else",
  "elif",
  "for",
  "while",
  "do",
  "break",
  "continue",
  "switch",
  "case",
  "default",
  "match",
  "loop",
  "try",
  "catch",
  "except",
  "finally",
  "raise",
  "throw",
  "throws",
  "yield",
  "async",
  "await",
  "pass",
  "defer",
  "go",
  "select",
]);

const LANGUAGE_KEYWORDS = new Set([
  // Declarations & types
  "int",
  "long",
  "short",
  "char",
  "float",
  "double",
  "bool",
  "boolean",
  "void",
  "unsigned",
  "signed",
  "size_t",
  "auto",
  "def",
  "class",
  "fn",
  "let",
  "mut",
  "const",
  "var",
  "val",
  "func",
  "function",
  "package",
  "import",
  "from",
  "as",
  "export",
  "public",
  "private",
  "protected",
  "static",
  "final",
  "struct",
  "enum",
  "impl",
  "trait",
  "type",
  "interface",
  "extends",
  "implements",
  "using",
  "namespace",
  "use",
  "mod",
  "pub",
  "crate",
  "new",
  "sizeof",
  "typeof",
  "typedef",
  // Literals & built-in language identifiers
  "true",
  "false",
  "True",
  "False",
  "None",
  "null",
  "NULL",
  "nullptr",
  "nil",
  "undefined",
  "self",
  "this",
  "super",
  "in",
  "is",
  "not",
  "and",
  "or",
  "lambda",
  "global",
  "nonlocal",
  "with",
  "del",
  "assert",
  "Some",
  "Ok",
  "Err",
  "Option",
  "Result",
  "Box",
  "Vec",
  "String",
  "std",
  "i8",
  "i16",
  "i32",
  "i64",
  "u8",
  "u16",
  "u32",
  "u64",
  "usize",
  "isize",
  "f32",
  "f64",
  "str",
  "string",
  "number",
  "any",
  "unknown",
  "never",
]);

const BUILTIN_FUNCTIONS = new Set([
  "main",
  "printf",
  "scanf",
  "puts",
  "putchar",
  "getchar",
  "malloc",
  "calloc",
  "free",
  "print",
  "println",
  "eprintln",
  "format",
  "len",
  "range",
  "enumerate",
  "input",
  "int",
  "str",
  "list",
  "dict",
  "set",
  "log",
  "Println",
  "Printf",
  "Print",
]);

function isWordStart(ch) {
  return (ch >= "a" && ch <= "z") || (ch >= "A" && ch <= "Z") || ch === "_";
}

function isWordChar(ch) {
  return isWordStart(ch) || (ch >= "0" && ch <= "9");
}

function isDigit(ch) {
  return ch >= "0" && ch <= "9";
}

function pushToken(tokens, type, text) {
  if (!text) {
    return;
  }
  const prev = tokens[tokens.length - 1];
  if (prev && prev.type === type) {
    prev.text += text;
  } else {
    tokens.push({ type, text });
  }
}

function tokenizeSingleLine(line, lang, state) {
  const tokens = [];
  const n = line.length;
  let i = 0;
  const isCStyle = lang !== "python";
  const hasPreprocessor = lang === "c" || lang === "cpp";

  while (i < n) {
    if (state.inBlockComment) {
      const closeIdx = line.indexOf("*/", i);
      if (closeIdx === -1) {
        pushToken(tokens, "comment", line.slice(i));
        i = n;
      } else {
        pushToken(tokens, "comment", line.slice(i, closeIdx + 2));
        i = closeIdx + 2;
        state.inBlockComment = false;
      }
      continue;
    }

    const ch = line[i];

    // Whitespace
    if (ch === " " || ch === "\t" || ch === "\r") {
      let j = i + 1;
      while (j < n && (line[j] === " " || line[j] === "\t" || line[j] === "\r")) {
        j += 1;
      }
      pushToken(tokens, "plain", line.slice(i, j));
      i = j;
      continue;
    }

    // Comments
    if (lang === "python" && ch === "#") {
      pushToken(tokens, "comment", line.slice(i));
      break;
    }

    if (isCStyle && ch === "/" && line[i + 1] === "/") {
      pushToken(tokens, "comment", line.slice(i));
      break;
    }

    if (isCStyle && ch === "/" && line[i + 1] === "*") {
      const closeIdx = line.indexOf("*/", i + 2);
      if (closeIdx === -1) {
        pushToken(tokens, "comment", line.slice(i));
        state.inBlockComment = true;
        break;
      }
      pushToken(tokens, "comment", line.slice(i, closeIdx + 2));
      i = closeIdx + 2;
      continue;
    }

    // C/C++ Preprocessor directives (#include, #define, #pragma, etc.)
    if (hasPreprocessor && ch === "#") {
      let j = i + 1;
      while (j < n && (line[j] === " " || line[j] === "\t")) {
        j += 1;
      }
      let wordEnd = j;
      while (wordEnd < n && isWordChar(line[wordEnd])) {
        wordEnd += 1;
      }
      pushToken(tokens, "directive", line.slice(i, wordEnd));
      i = wordEnd;

      // Angle-bracket header right after #include
      if (line.slice(j, wordEnd) === "include") {
        let wsEnd = i;
        while (wsEnd < n && (line[wsEnd] === " " || line[wsEnd] === "\t")) {
          wsEnd += 1;
        }
        if (wsEnd > i) {
          pushToken(tokens, "plain", line.slice(i, wsEnd));
          i = wsEnd;
        }
        if (i < n && line[i] === "<") {
          const closeAngle = line.indexOf(">", i + 1);
          if (closeAngle !== -1) {
            pushToken(tokens, "header", line.slice(i, closeAngle + 1));
            i = closeAngle + 1;
          }
        }
      }
      continue;
    }

    // Strings & char literals ("...", '...', `...`)
    if (ch === '"' || ch === "'" || ch === "`") {
      const quote = ch;
      let j = i + 1;
      while (j < n) {
        if (line[j] === "\\") {
          j += 2;
          continue;
        }
        if (line[j] === quote) {
          j += 1;
          break;
        }
        j += 1;
      }
      pushToken(tokens, "string", line.slice(i, j));
      i = j;
      continue;
    }

    // Numbers (integers, floats, hex, binary)
    if (isDigit(ch)) {
      let j = i + 1;
      if (ch === "0" && (line[j] === "x" || line[j] === "X" || line[j] === "b" || line[j] === "B")) {
        j += 1;
        while (j < n && /[0-9a-fA-F_]/.test(line[j])) {
          j += 1;
        }
      } else {
        while (j < n && (isDigit(line[j]) || line[j] === "_")) {
          j += 1;
        }
        if (line[j] === "." && isDigit(line[j + 1] || "")) {
          j += 1;
          while (j < n && (isDigit(line[j]) || line[j] === "_")) {
            j += 1;
          }
        }
      }
      while (j < n && /[uUlLfFiIuU0-9]/.test(line[j])) {
        j += 1;
      }
      pushToken(tokens, "number", line.slice(i, j));
      i = j;
      continue;
    }

    // Identifiers, keywords, functions, and member properties
    if (isWordStart(ch)) {
      let j = i + 1;
      while (j < n && isWordChar(line[j])) {
        j += 1;
      }
      const word = line.slice(i, j);

      // Look ahead past optional whitespace or Rust macro `!` for `(`
      let k = j;
      if (lang === "rust" && line[k] === "!") {
        k += 1;
      }
      while (k < n && (line[k] === " " || line[k] === "\t")) {
        k += 1;
      }
      const followedByParen = line[k] === "(";

      // Check if preceded immediately by member access (`.` / `->` / `::`)
      let prevIdx = tokens.length - 1;
      const prevText = prevIdx >= 0 ? tokens[prevIdx].text : "";
      const isMember = prevText.endsWith(".") || prevText.endsWith("->") || prevText.endsWith("::");

      if (CONTROL_KEYWORDS.has(word)) {
        pushToken(tokens, "control", word);
      } else if (LANGUAGE_KEYWORDS.has(word) && !followedByParen) {
        pushToken(tokens, "keyword", word);
      } else if (followedByParen || BUILTIN_FUNCTIONS.has(word)) {
        if (lang === "rust" && line[j] === "!") {
          pushToken(tokens, "function", `${word}!`);
          i = j + 1;
          continue;
        }
        pushToken(tokens, "function", word);
      } else if (isMember) {
        pushToken(tokens, "property", word);
      } else if (LANGUAGE_KEYWORDS.has(word)) {
        pushToken(tokens, "keyword", word);
      } else {
        pushToken(tokens, "plain", word);
      }
      i = j;
      continue;
    }

    // Multi-char operators (`->`, `::`, `==`, `!=`, `<=`, `>=`, `<<`, `>>`, `&&`, `||`)
    const two = line.slice(i, i + 2);
    if (
      two === "->" ||
      two === "=>" ||
      two === "::" ||
      two === "==" ||
      two === "!=" ||
      two === "<=" ||
      two === ">=" ||
      two === "<<" ||
      two === ">>" ||
      two === "&&" ||
      two === "||" ||
      two === ":="
    ) {
      pushToken(tokens, "punctuation", two);
      i += 2;
      continue;
    }

    pushToken(tokens, "punctuation", ch);
    i += 1;
  }

  return tokens;
}

/**
 * Tokenizes multi-line source code into per-line token arrays cleanly.
 * @param {string} sourceCode
 * @param {string} language
 * @returns {Array<Array<{ type: string, text: string }>>}
 */
export function tokenizeCodeLines(sourceCode, language = "python") {
  const lang = (language || "python").toLowerCase();
  const lines = (sourceCode || "").split("\n");
  const state = { inBlockComment: false };
  return lines.map((line) => tokenizeSingleLine(line, lang, state));
}
