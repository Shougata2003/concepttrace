import { memo } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

const MARKDOWN_COMPONENTS = {
  code({ className, children, ...props }) {
    const isBlock = Boolean(className) || String(children).includes("\n");
    if (isBlock) {
      return (
        <pre className="md-code-block">
          <code className={className} {...props}>
            {children}
          </code>
        </pre>
      );
    }
    return (
      <code className="inline-code-pill" {...props}>
        {children}
      </code>
    );
  },
  a({ href, children, ...props }) {
    const safeHref =
      typeof href === "string" && (href.startsWith("https://") || href.startsWith("http://"))
        ? href
        : "#";
    return (
      <a href={safeHref} target="_blank" rel="noopener noreferrer" {...props}>
        {children}
      </a>
    );
  },
};

function SafeMarkdownBase({ content, className = "" }) {
  if (content === undefined || content === null || content === "") {
    return null;
  }
  const text = typeof content === "string" ? content : String(content);
  return (
    <div className={`safe-markdown ${className}`.trim()}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN_COMPONENTS}>
        {text}
      </ReactMarkdown>
    </div>
  );
}

const SafeMarkdown = memo(SafeMarkdownBase);
export default SafeMarkdown;
