import { createElement, type ReactNode } from "react";

type Props = { content: string; className?: string };

function isSafeHref(href: string): boolean {
  const t = href.trim().toLowerCase();
  return t.startsWith("https://") || t.startsWith("http://") || t.startsWith("mailto:");
}

type InlineToken =
  | { type: "code" | "link" | "bold"; index: number; match: RegExpMatchArray }
  | { type: "italic"; index: number; rawIndex: number; match: RegExpMatchArray };

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let remaining = text;
  let key = 0;
  const pushText = (t: string) => { if (t) nodes.push(t); };

  while (remaining.length > 0) {
    const codeMatch = remaining.match(/`([^`]+)`/);
    const linkMatch = remaining.match(/\[([^\]]+)\]\(([^)]+)\)/);
    const boldMatch = remaining.match(/\*\*([^*]+)\*\*/);
    const italicMatch = remaining.match(/(^|[^*])\*([^*\n]+)\*(?!\*)|_([^_\n]+)_/);

    const candidates: InlineToken[] = [];
    if (codeMatch && codeMatch.index !== undefined) candidates.push({ type: "code", index: codeMatch.index, match: codeMatch });
    if (linkMatch && linkMatch.index !== undefined) candidates.push({ type: "link", index: linkMatch.index, match: linkMatch });
    if (boldMatch && boldMatch.index !== undefined) candidates.push({ type: "bold", index: boldMatch.index, match: boldMatch });
    if (italicMatch && italicMatch.index !== undefined) {
      const rawIndex = italicMatch.index;
      const prefixLen = italicMatch[1] ? italicMatch[1].length : 0;
      candidates.push({ type: "italic", index: rawIndex + prefixLen, rawIndex, match: italicMatch });
    }

    if (candidates.length === 0) { pushText(remaining); break; }
    candidates.sort((a, b) => a.index - b.index || a.match[0].length - b.match[0].length);
    const next = candidates[0];
    const emitIndex = next.type === "italic" ? next.rawIndex : next.index;
    if (emitIndex > 0) pushText(remaining.slice(0, emitIndex));

    if (next.type === "code") {
      nodes.push(<code key={`${keyPrefix}-c-${key++}`} className="md-inline-code">{next.match[1]}</code>);
      remaining = remaining.slice(next.index + next.match[0].length);
      continue;
    }
    if (next.type === "link") {
      const label = next.match[1];
      const href = next.match[2];
      if (isSafeHref(href)) {
        nodes.push(<a key={`${keyPrefix}-l-${key++}`} href={href} target="_blank" rel="noreferrer noopener" className="md-link">{label}</a>);
      } else {
        pushText(next.match[0]);
      }
      remaining = remaining.slice(next.index + next.match[0].length);
      continue;
    }
    if (next.type === "bold") {
      nodes.push(<strong key={`${keyPrefix}-b-${key++}`}>{next.match[1]}</strong>);
      remaining = remaining.slice(next.index + next.match[0].length);
      continue;
    }
    // italic
    const prefix = next.match[1] ?? "";
    const content = next.match[2] ?? next.match[3] ?? "";
    if (prefix) pushText(prefix);
    nodes.push(<em key={`${keyPrefix}-i-${key++}`}>{content}</em>);
    remaining = remaining.slice((next.type === "italic" ? next.rawIndex : next.index) + next.match[0].length);
  }

  return nodes;
}

function splitTableRow(line: string): string[] {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
}
function isTableSeparator(line: string): boolean {
  return /^\|?[\s:-]+\|[\s|:-]+$/.test(line.trim());
}

export function MarkdownContent({ content, className }: Props) {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  let blockKey = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (line.trim().startsWith("```")) {
      const lang = line.trim().slice(3).trim();
      i += 1;
      const codeLines: string[] = [];
      while (i < lines.length && !lines[i].trim().startsWith("```")) { codeLines.push(lines[i]); i += 1; }
      if (i < lines.length) i += 1;
      blocks.push(
        <div key={`b-${blockKey++}`} className="md-code-block">
          {lang && <div className="md-code-lang">{lang}</div>}
          <pre><code>{codeLines.join("\n")}</code></pre>
        </div>
      );
      continue;
    }

    if (line.includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const headers = splitTableRow(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim() !== "") { rows.push(splitTableRow(lines[i])); i += 1; }
      blocks.push(
        <div key={`b-${blockKey++}`} className="md-table-wrap">
          <table className="md-table">
            <thead><tr>{headers.map((h, idx) => <th key={idx}>{renderInline(h, `th-${blockKey}-${idx}`)}</th>)}</tr></thead>
            <tbody>
              {rows.map((row, rIdx) => (
                <tr key={rIdx}>{headers.map((_, cIdx) => <td key={cIdx}>{renderInline(row[cIdx] ?? "", `td-${blockKey}-${rIdx}-${cIdx}`)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    const heading = line.match(/^(#{1,3})\s+(.*)$/);
    if (heading) {
      const level = heading[1].length;
      const tag = level === 1 ? "h3" : level === 2 ? "h4" : "h5";
      blocks.push(createElement(tag, { key: `b-${blockKey++}`, className: `md-heading md-h${level}` }, renderInline(heading[2], `h-${blockKey}`)));
      i += 1;
      continue;
    }

    if (/^\s*[-*]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) { items.push(lines[i].replace(/^\s*[-*]\s+/, "")); i += 1; }
      blocks.push(<ul key={`b-${blockKey++}`} className="md-list">{items.map((item, idx) => <li key={idx}>{renderInline(item, `ul-${blockKey}-${idx}`)}</li>)}</ul>);
      continue;
    }

    if (/^\s*\d+\.\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) { items.push(lines[i].replace(/^\s*\d+\.\s+/, "")); i += 1; }
      blocks.push(<ol key={`b-${blockKey++}`} className="md-list md-list-ol">{items.map((item, idx) => <li key={idx}>{renderInline(item, `ol-${blockKey}-${idx}`)}</li>)}</ol>);
      continue;
    }

    if (line.trim() === "") { i += 1; continue; }

    const paraLines: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() !== "" &&
      !lines[i].trim().startsWith("```") &&
      !/^(#{1,3})\s+/.test(lines[i]) &&
      !/^\s*[-*]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i]) &&
      !(lines[i].includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1]))
    ) { paraLines.push(lines[i]); i += 1; }
    if (paraLines.length > 0) {
      blocks.push(<p key={`b-${blockKey++}`} className="md-p">{paraLines.map((pl, idx) => <span key={idx}>{idx > 0 && <br />}{renderInline(pl, `p-${blockKey}-${idx}`)}</span>)}</p>);
    }
  }

  return <div className={`md-content ${className || ""}`.trim()}>{blocks}</div>;
}
